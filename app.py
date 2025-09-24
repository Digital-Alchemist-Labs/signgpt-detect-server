import json
import yaml
import time
import numpy as np
import cv2
import mediapipe as mp
import signal
import sys
try:
    from openvino.runtime import Core
except ImportError:
    try:
        from openvino import Core
    except ImportError:
        Core = None
from fastapi import FastAPI, WebSocket, HTTPException, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
import base64
import asyncio
import logging
import os

# Configure logging with environment-based level
log_level = os.getenv('LOG_LEVEL', 'INFO').upper()
logging.basicConfig(level=getattr(logging, log_level, logging.INFO))
logger = logging.getLogger(__name__)

app = FastAPI(title="SignGPT Server",
              description="Sign Language Processing API", version="1.0.0")

# Signal handler for floating point exceptions


def signal_handler(signum, frame):
    logger.error(f"Received signal {signum}. Shutting down gracefully...")
    sys.exit(1)


# Register signal handlers
signal.signal(signal.SIGFPE, signal_handler)  # Floating point exception
signal.signal(signal.SIGSEGV, signal_handler)  # Segmentation fault

# CORS 설정 - Koyeb 최적화
allowed_origins = os.getenv('ALLOWED_ORIGINS', '*').split(',')
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,  # 환경 변수로 설정 가능
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Pydantic 모델


class KeypointData(BaseModel):
    keypoints: List[List[float]]
    timestamp: float


class ProcessRequest(BaseModel):
    keypoints: List[float]


class RecognitionResult(BaseModel):
    recognized_word: str
    confidence: float
    timestamp: float


class CameraFlipRequest(BaseModel):
    flip: bool


class SignLanguageProcessor:
    def __init__(self):
        self.hands_keypoints = []
        self.mp_holistic = mp.solutions.holistic
        self.mp_hands = mp.solutions.hands
        self.mp_drawing = mp.solutions.drawing_utils

        # Recognition state management for timing control
        self.is_recognizing = False
        self.last_recognition_time = 0
        self.recognition_in_progress = False

        # Koyeb 최적화: 환경 변수로 설정 가능하도록 수정
        # Maximum keypoints to store
        self.max_buffer_size = int(os.getenv('MAX_BUFFER_SIZE', '120'))
        self.frame_counter = 0      # Counter for frame skipping

        # Load configuration
        try:
            config_path = os.path.join(os.path.dirname(
                __file__), "configs", "default.yaml")
            with open(config_path, 'r', encoding='utf-8') as f:
                cfg = yaml.load(f, Loader=yaml.FullLoader)
            self.num_classes = cfg["num_classes"]
            self.ckpt_name = cfg["ckpt_name"]
            logger.info("Configuration loaded successfully")
        except Exception as e:
            logger.error("Failed to load config: %s", e)
            self.num_classes = 7
            self.ckpt_name = "ckpts/epoch300_6words.ckpt"

        # Korean labels - same as reference implementation
        self.korean = [
            "", "안녕하세요", "서울", "부산", "거리", "무엇", "너"
        ]

        # Recognition parameters - optimized for real-time processing
        # Koyeb 최적화: 환경 변수로 설정 가능하도록 수정
        self.confidence_threshold = 0.6
        # Increased for better accuracy
        self.min_frames_required = int(os.getenv('MIN_FRAMES_REQUIRED', '30'))
        self.recognition_interval = float(
            # Reduced for faster response
            os.getenv('RECOGNITION_INTERVAL', '1.0'))
        # Skip every N frames to reduce load
        self.frame_skip_rate = int(os.getenv('FRAME_SKIP_RATE', '2'))

        # Camera settings
        self.flip_camera = False         # Camera horizontal flip (mirror mode)

        # Load OpenVINO model with fallback options
        self.use_dummy_model = os.getenv(
            'USE_DUMMY_MODEL', 'false').lower() == 'true'
        skip_model_loading = os.getenv(
            'SKIP_MODEL_LOADING', 'false').lower() == 'true'

        if skip_model_loading:
            logger.warning(
                "Model loading skipped due to SKIP_MODEL_LOADING environment variable")
            self.compiled_model = None
        elif self.use_dummy_model:
            logger.warning("Using dummy model for testing")
            self.compiled_model = "dummy"  # Special marker for dummy mode
        else:
            self.compiled_model = self.load_openvino_model()
            # If model loading fails, fall back to dummy mode
            if self.compiled_model is None:
                logger.warning(
                    "Model loading failed, falling back to dummy mode")
                self.use_dummy_model = True
                self.compiled_model = "dummy"

        if self.compiled_model and self.compiled_model != "dummy":
            try:
                self.input_layer = self.compiled_model.input(0)
                self.output_layer = self.compiled_model.output(0)
                logger.info("OpenVINO model initialized successfully")
            except Exception as e:
                logger.error("Failed to initialize model layers: %s", e)
                logger.warning("Falling back to dummy mode")
                self.use_dummy_model = True
                self.compiled_model = "dummy"

    def load_openvino_model(self):
        """Load OpenVINO model from local files with enhanced error handling"""
        try:
            # Check if OpenVINO Core is available
            if Core is None:
                logger.warning("OpenVINO not available, model loading skipped")
                return None

            # Create OpenVINO Core instance
            ie = Core()
            model_dir = os.path.join(os.path.dirname(
                __file__), "ckpts", "openvino_ir")
            model_xml = os.path.join(model_dir, "model.xml")
            model_bin = os.path.join(model_dir, "model.bin")

            # Check if model files exist
            if not os.path.exists(model_xml) or not os.path.exists(model_bin):
                logger.warning(
                    "OpenVINO model files not found at %s", model_dir)
                logger.warning(
                    "Server will run without recognition capability")
                return None

            # Validate model files are not empty
            if os.path.getsize(model_xml) == 0 or os.path.getsize(model_bin) == 0:
                logger.warning("OpenVINO model files are empty")
                return None

            logger.info("Loading OpenVINO model from %s", model_dir)

            # Read model with error handling
            try:
                model = ie.read_model(model=model_xml, weights=model_bin)
            except Exception as e:
                logger.error("Failed to read OpenVINO model: %s", e)
                return None

            # Compile model with CPU device and enhanced error handling
            try:
                import threading
                import time

                # Try different CPU configurations for OpenVINO 2024.1.0
                cpu_configs = [
                    {},  # Default config first (most likely to work)
                    {"PERFORMANCE_HINT": "LATENCY"},
                    {"INFERENCE_NUM_THREADS": "1"},
                    {"ENABLE_CPU_PINNING": "NO"},
                ]

                compiled_model = None
                for i, config in enumerate(cpu_configs):
                    try:
                        logger.info(
                            f"Trying CPU config {i+1}/{len(cpu_configs)}: {config}")

                        # Add timeout to prevent hanging
                        def compile_with_timeout():
                            nonlocal compiled_model
                            try:
                                compiled_model = ie.compile_model(
                                    model=model,
                                    device_name="CPU",
                                    config=config
                                )
                            except Exception as e:
                                logger.warning(f"Compilation failed: {e}")

                        # Run compilation in separate thread with timeout
                        thread = threading.Thread(target=compile_with_timeout)
                        thread.daemon = True
                        thread.start()
                        thread.join(timeout=30)  # 30 second timeout

                        if thread.is_alive():
                            logger.warning(
                                f"Config {config} timed out after 30 seconds")
                            continue

                        if compiled_model is not None:
                            logger.info(
                                f"OpenVINO model compiled successfully with config: {config}")
                            break
                        else:
                            logger.warning(f"Config {config} failed")

                    except Exception as config_e:
                        logger.warning(f"Config {config} failed: {config_e}")
                        continue

                if compiled_model is None:
                    logger.error("All CPU configurations failed or timed out")
                    return None

                return compiled_model
            except Exception as e:
                logger.error("Failed to compile OpenVINO model: %s", e)
                return None

        except Exception as e:
            logger.error("Unexpected error during model loading: %s", e)
            return None

    def landmarkxy2list(self, landmark_list):
        """Convert MediaPipe landmarks to coordinate list"""
        keypoints = []
        for i in range(21):
            keypoints.extend([
                landmark_list.landmark[i].x,
                landmark_list.landmark[i].y,
            ])
        return keypoints

    def process_video_frame(self, image):
        """Process video frame and extract keypoints with optional camera flip"""
        # Use same MediaPipe parameters as reference implementation
        with self.mp_holistic.Holistic(
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5
        ) as holistic:
            image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

            # Apply camera flip if enabled
            if self.flip_camera:
                image = cv2.flip(image, 1)

            image.flags.writeable = False
            results = holistic.process(image)
            image.flags.writeable = True
            image = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)

            keypoints_data = None
            # Require both hands for recognition - same as reference
            if results.right_hand_landmarks and results.left_hand_landmarks:
                keypoints_on_frame = []
                keypoints_on_frame.extend(
                    self.landmarkxy2list(results.left_hand_landmarks))
                keypoints_on_frame.extend(
                    self.landmarkxy2list(results.right_hand_landmarks))
                keypoints_data = keypoints_on_frame

            return keypoints_data, results

    def validate_keypoints(self, keypoints):
        """Validate keypoints quality - simplified version"""
        if not keypoints or len(keypoints) != 84:
            return False

        # Basic range check
        keypoints_array = np.array(keypoints)
        if np.any(keypoints_array < 0) or np.any(keypoints_array > 1):
            return False

        return True

    def add_keypoints(self, keypoints):
        """Add keypoints to collection with validation and timing control"""
        # Skip frames to reduce processing load
        self.frame_counter += 1
        if self.frame_counter % self.frame_skip_rate != 0:
            return False

        if self.validate_keypoints(keypoints):
            # Manage buffer size to prevent memory issues
            if len(self.hands_keypoints) >= self.max_buffer_size:
                # Remove oldest frames (FIFO)
                # Keep last 100 frames
                self.hands_keypoints = self.hands_keypoints[20:]

            self.hands_keypoints.append(keypoints)
            return True
        else:
            logger.warning("Invalid keypoints rejected")
            return False

    def can_recognize(self):
        """Check if recognition can be performed based on timing"""
        current_time = time.time()
        return (current_time - self.last_recognition_time >= self.recognition_interval and
                not self.recognition_in_progress and
                len(self.hands_keypoints) >= self.min_frames_required)

    def recognize_sign(self):
        """Recognize sign language with timing control and enhanced error handling"""
        if not self.compiled_model:
            logger.warning("Model not loaded - recognition unavailable")
            return None, 0

        # Check if we can perform recognition
        if not self.can_recognize():
            return None, 0

        # Handle dummy model mode
        if self.use_dummy_model or self.compiled_model == "dummy":
            return self._dummy_recognize()

        # Set recognition in progress to prevent concurrent calls
        self.recognition_in_progress = True
        current_time = time.time()

        try:
            if len(self.hands_keypoints) > 0:
                # Validate keypoints data
                try:
                    hands_keypoints = np.array(
                        self.hands_keypoints, dtype=np.float32)
                    frames_len = hands_keypoints.shape[0]

                    if frames_len == 0:
                        logger.warning("No valid keypoints for recognition")
                        return None, 0

                except Exception as e:
                    logger.error(
                        "Error converting keypoints to numpy array: %s", e)
                    return None, 0

                try:
                    # Use same sampling strategy as reference
                    ids = np.round(np.linspace(
                        0, frames_len - 1, 60)).astype(int)
                    keypoint_sequence = hands_keypoints[ids, ...]

                    # Validate input shape
                    expected_shape = (60, 84)
                    if keypoint_sequence.shape != expected_shape:
                        logger.error("Invalid keypoint sequence shape: %s, expected: %s",
                                     keypoint_sequence.shape, expected_shape)
                        return None, 0

                    # OpenVINO input format - same as reference
                    input_data = keypoint_sequence.reshape(
                        1, 60, 42, 2).astype(np.float32)

                    # Validate for NaN or infinite values
                    if np.any(np.isnan(input_data)) or np.any(np.isinf(input_data)):
                        logger.error(
                            "Input data contains NaN or infinite values")
                        return None, 0

                except Exception as e:
                    logger.error("Error preparing input data: %s", e)
                    return None, 0

                try:
                    # OpenVINO inference with error handling
                    output = self.compiled_model([input_data])[
                        self.output_layer]

                    # Validate output
                    if output is None or len(output) == 0:
                        logger.error("Model inference returned empty output")
                        return None, 0

                    # Softmax application with numerical stability
                    output_max = np.max(output)
                    exp_out = np.exp(output - output_max)
                    softmax_out = exp_out / np.sum(exp_out)

                    # Validate softmax output
                    if np.any(np.isnan(softmax_out)) or np.any(np.isinf(softmax_out)):
                        logger.error(
                            "Softmax output contains NaN or infinite values")
                        return None, 0

                    label_index = np.argmax(softmax_out)
                    confidence = float(softmax_out[0, label_index])

                    # Apply confidence threshold
                    if confidence < self.confidence_threshold:
                        logger.info("Low confidence: %.4f < %.4f",
                                    confidence, self.confidence_threshold)
                        return None, confidence

                    label = self.korean[label_index] if label_index < len(
                        self.korean) else ""
                    logger.info(
                        "Recognition successful: %s (confidence: %.4f)", label, confidence)

                    # Update timing and clear processed frames for next recognition
                    self.last_recognition_time = current_time
                    # Keep only recent frames to prevent overlap
                    self.hands_keypoints = self.hands_keypoints[-20:] if len(
                        self.hands_keypoints) > 20 else []

                    return label, confidence

                except Exception as e:
                    logger.error("Error during model inference: %s", e)
                    return None, 0

            return None, 0

        except Exception as e:
            logger.error("Unexpected recognition error: %s", e)
            return None, 0

        finally:
            # Always reset recognition in progress flag
            self.recognition_in_progress = False

    def _dummy_recognize(self):
        """Dummy recognition for testing without actual model"""
        import random

        # Set recognition in progress to prevent concurrent calls
        self.recognition_in_progress = True
        current_time = time.time()

        try:
            if len(self.hands_keypoints) > 0:
                # Simulate processing time
                time.sleep(0.1)

                # Return random word with confidence
                available_words = ["안녕하세요", "서울", "부산", "거리", "무엇", "너"]
                selected_word = random.choice(available_words)
                confidence = random.uniform(0.6, 0.9)

                logger.info("Dummy recognition: %s (confidence: %.4f)",
                            selected_word, confidence)

                # Update timing and clear processed frames
                self.last_recognition_time = current_time
                self.hands_keypoints = self.hands_keypoints[-20:] if len(
                    self.hands_keypoints) > 20 else []

                return selected_word, confidence

            return None, 0

        except Exception as e:
            logger.error("Dummy recognition error: %s", e)
            return None, 0

        finally:
            # Always reset recognition in progress flag
            self.recognition_in_progress = False

    def clear_keypoints(self):
        """Clear collected keypoints and reset timing"""
        self.hands_keypoints = []
        self.frame_counter = 0
        self.last_recognition_time = 0
        self.recognition_in_progress = False
        logger.info("Keypoints cleared, timing reset")

    def set_camera_flip(self, flip: bool):
        """Set camera flip mode"""
        self.flip_camera = flip
        logger.info("Camera flip set to: %s", flip)
        return True

    def get_camera_flip(self):
        """Get current camera flip setting"""
        return self.flip_camera

    def get_recognition_stats(self):
        """Get current recognition statistics"""
        current_time = time.time()
        return {
            "total_frames": len(self.hands_keypoints),
            "min_frames_required": self.min_frames_required,
            "confidence_threshold": self.confidence_threshold,
            "model_loaded": self.compiled_model is not None,
            "ready_for_recognition": self.can_recognize(),
            "recognition_interval": self.recognition_interval,
            "recognition_in_progress": self.recognition_in_progress,
            "time_until_next_recognition": max(0, self.recognition_interval - (current_time - self.last_recognition_time)),
            "frame_skip_rate": self.frame_skip_rate,
            "max_buffer_size": self.max_buffer_size,
            "camera_flip": self.flip_camera
        }


# Global processor instance
processor = SignLanguageProcessor()

# WebSocket connection manager


class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def send_personal_message(self, message: str, websocket: WebSocket):
        try:
            await websocket.send_text(message)
        except Exception as e:
            logger.error("Failed to send message: %s", e)

    async def broadcast(self, message: str):
        # Create a copy to avoid modification during iteration
        for connection in self.active_connections[:]:
            try:
                await connection.send_text(message)
            except Exception as e:
                logger.error("Failed to broadcast message: %s", e)
                self.active_connections.remove(connection)


manager = ConnectionManager()

# API Endpoints


@app.get("/")
async def root():
    return {"message": "SignGPT Server is running", "version": "2.0.0"}


@app.get("/health")
async def health_check():
    model_status = "loaded" if processor.compiled_model and processor.compiled_model != "dummy" else "dummy" if processor.use_dummy_model else "not_loaded"
    return {
        "status": "healthy",
        "model_loaded": processor.compiled_model is not None,
        "model_status": model_status,
        "model_path": "ckpts/openvino_ir/",
        "available_words": len(processor.korean),
        "dummy_mode": processor.use_dummy_model
    }


@app.post("/process-keypoints")
async def process_keypoints(request: ProcessRequest):
    """Process keypoints and add to collection"""
    try:
        success = processor.add_keypoints(request.keypoints)
        if success:
            return {
                "status": "success",
                "message": "Keypoints added",
                "total_frames": len(processor.hands_keypoints)
            }
        else:
            return {
                "status": "warning",
                "message": "Keypoints validation failed",
                "total_frames": len(processor.hands_keypoints)
            }
    except Exception as e:
        logger.error("Error processing keypoints: %s", e)
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.post("/recognize")
async def recognize():
    """Recognize sign language from collected keypoints"""
    try:
        label, confidence = processor.recognize_sign()
        result = RecognitionResult(
            recognized_word=label or "",
            confidence=confidence,
            timestamp=time.time()
        )
        return result
    except Exception as e:
        logger.error("Recognition error: %s", e)
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.post("/clear")
async def clear_keypoints():
    """Clear collected keypoints"""
    try:
        processor.clear_keypoints()
        return {"status": "success", "message": "Keypoints cleared"}
    except Exception as e:
        logger.error("Error clearing keypoints: %s", e)
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/status")
async def get_status():
    """Get current status of the processor"""
    stats = processor.get_recognition_stats()
    stats["available_words"] = processor.korean
    return stats


@app.post("/camera/flip")
async def set_camera_flip(request: CameraFlipRequest):
    """Set camera flip mode"""
    try:
        success = processor.set_camera_flip(request.flip)
        return {
            "status": "success",
            "message": f"Camera flip set to {request.flip}",
            "camera_flip": processor.get_camera_flip()
        }
    except Exception as e:
        logger.error("Error setting camera flip: %s", e)
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/camera/flip")
async def get_camera_flip():
    """Get current camera flip setting"""
    return {
        "camera_flip": processor.get_camera_flip(),
        "status": "success"
    }


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            # Receive keypoint data
            data = await websocket.receive_text()
            keypoint_data = json.loads(data)

            if keypoint_data.get("action") == "add_keypoints":
                keypoints = keypoint_data.get("keypoints", [])

                # Process keypoint data with validation
                if isinstance(keypoints, list) and len(keypoints) > 0:
                    valid_count = 0
                    invalid_count = 0
                    # Process each keypoint with validation
                    for kp in keypoints:
                        if isinstance(kp, list) and len(kp) == 84:
                            if processor.add_keypoints(kp):
                                valid_count += 1
                            else:
                                invalid_count += 1
                        else:
                            invalid_count += 1
                            logger.warning(
                                "Invalid keypoint format: expected 84 dimensions, got %s",
                                len(kp) if isinstance(kp, list) else type(kp))

                    logger.info(
                        "Processed keypoints - Valid: %d, Invalid: %d, Total frames: %d",
                        valid_count, invalid_count, len(processor.hands_keypoints))

                    await manager.send_personal_message(
                        json.dumps({
                            "type": "keypoints_added",
                            "total_frames": len(processor.hands_keypoints),
                            "valid_count": valid_count,
                            "invalid_count": invalid_count
                        }),
                        websocket
                    )

            elif keypoint_data.get("action") == "recognize":
                logger.info("Recognition requested, available frames: %d", len(
                    processor.hands_keypoints))

                # Check if recognition can be performed
                if processor.can_recognize():
                    label, confidence = processor.recognize_sign()
                    result = {
                        "type": "recognition_result",
                        "recognized_word": label or "",
                        "confidence": confidence,
                        "timestamp": time.time(),
                        "frames_used": len(processor.hands_keypoints)
                    }
                    logger.info(
                        "Recognition result: %s (confidence: %.4f)", label or "None", confidence)
                else:
                    # Recognition not ready - provide feedback
                    result = {
                        "type": "recognition_not_ready",
                        "message": "Recognition not ready - waiting for interval or insufficient frames",
                        "frames_available": len(processor.hands_keypoints),
                        "frames_required": processor.min_frames_required,
                        "can_recognize_in": max(0, processor.recognition_interval - (time.time() - processor.last_recognition_time)),
                        "timestamp": time.time()
                    }
                    logger.info("Recognition not ready - frames: %d, interval remaining: %.1fs",
                                len(processor.hands_keypoints),
                                max(0, processor.recognition_interval - (time.time() - processor.last_recognition_time)))

                await manager.send_personal_message(json.dumps(result), websocket)

            elif keypoint_data.get("action") == "clear":
                logger.info("Clearing keypoints")
                processor.clear_keypoints()
                await manager.send_personal_message(
                    json.dumps(
                        {"type": "cleared", "message": "Keypoints cleared"}),
                    websocket
                )

            elif keypoint_data.get("action") == "set_camera_flip":
                flip_value = keypoint_data.get("flip", True)
                processor.set_camera_flip(flip_value)
                result = {
                    "type": "camera_flip_updated",
                    "camera_flip": processor.get_camera_flip(),
                    "message": f"Camera flip set to {flip_value}",
                    "timestamp": time.time()
                }
                logger.info("Camera flip set to: %s", flip_value)
                await manager.send_personal_message(json.dumps(result), websocket)

    except WebSocketDisconnect:
        manager.disconnect(websocket)
        logger.info("WebSocket client disconnected")
    except Exception as e:
        logger.error("WebSocket error: %s", e)
        manager.disconnect(websocket)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")
