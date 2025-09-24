#!/usr/bin/env python3
"""
SignGPT Server Startup Script
"""

import os
import sys
import subprocess
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def check_dependencies():
    """Check if required dependencies are installed"""
    try:
        import fastapi
        import uvicorn
        import cv2
        import mediapipe
        import numpy
        import openvino
        import yaml
        logger.info("All dependencies are installed")
        return True
    except ImportError as e:
        logger.error(f"Missing dependency: {e}")
        logger.info("Please install dependencies with: pip install -r requirements.txt")
        return False

def check_model_files():
    """Check if OpenVINO model files exist"""
    # 현재 디렉토리 기준으로 모델 파일 경로 설정
    current_dir = os.path.dirname(os.path.abspath(__file__))
    model_xml = os.path.join(current_dir, "ckpts", "openvino_ir", "model.xml")
    model_bin = os.path.join(current_dir, "ckpts", "openvino_ir", "model.bin")
    
    if os.path.exists(model_xml) and os.path.exists(model_bin):
        logger.info("Model files found")
        return True
    else:
        logger.error("Model files not found. Please check the model path.")
        logger.error(f"Expected: {model_xml}")
        logger.error(f"Expected: {model_bin}")
        return False

def start_server():
    """Start the FastAPI server"""
    try:
        logger.info("Starting SignGPT Server...")
        # 환경 변수에서 포트 읽기 (Koyeb 지원)
        port = os.getenv("PORT", "8000")
        subprocess.run([
            "uvicorn", "app:app", 
            "--host", "0.0.0.0", 
            "--port", port, 
            "--reload"
        ], check=True)
    except subprocess.CalledProcessError as e:
        logger.error(f"Failed to start server: {e}")
        return False
    except KeyboardInterrupt:
        logger.info("Server stopped by user")
        return True

def main():
    """Main function"""
    logger.info("SignGPT Server Initialization")
    logger.info("=" * 40)
    
    # Check dependencies
    if not check_dependencies():
        sys.exit(1)
    
    # Check model files
    if not check_model_files():
        logger.warning("Model files not found. Server will start but recognition may not work.")
    
    # Start server
    start_server()

if __name__ == "__main__":
    main()
