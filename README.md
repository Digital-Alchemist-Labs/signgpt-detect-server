# SignGPT Detection Server

한국 수어 인식을 위한 FastAPI 기반 서버입니다. OpenVINO와 MediaPipe를 사용하여 실시간 수어 인식을 제공합니다.

## 기능

- 실시간 수어 인식
- WebSocket을 통한 실시간 통신
- REST API 엔드포인트
- OpenVINO를 사용한 최적화된 추론
- MediaPipe를 통한 손 키포인트 추출
- 카메라 플립 기능

## 요구사항

- Python 3.11+
- OpenVINO 모델 파일 (`ckpts/openvino_ir/model.xml`, `ckpts/openvino_ir/model.bin`)

## 설치 및 실행

### 로컬 설치

1. 저장소 클론

```bash
git clone <repository-url>
cd signgpt-detect-server
```

2. 가상환경 생성 및 활성화

```bash
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
```

3. 의존성 설치

```bash
pip install -r requirements.txt
```

4. 서버 실행

```bash
python start_server.py
# 또는
uvicorn app:app --host 0.0.0.0 --port 8000 --reload
```

### Docker를 사용한 설치

#### Docker Compose 사용 (권장)

1. 저장소 클론

```bash
git clone <repository-url>
cd signgpt-detect-server
```

2. Docker Compose로 빌드 및 실행

```bash
docker-compose up --build
```

3. 서버 접속

- API: http://localhost:8000
- Health Check: http://localhost:8000/health
- API 문서: http://localhost:8000/docs

#### Docker 직접 사용

1. Docker 이미지 빌드

```bash
docker build -t signgpt-detect-server .
```

2. 컨테이너 실행

```bash
docker run -d \
  --name signgpt-server \
  -p 8000:8000 \
  -v $(pwd)/ckpts:/app/ckpts:ro \
  -v $(pwd)/configs:/app/configs:ro \
  signgpt-detect-server
```

### Koyeb 클라우드 배포

1. 배포 스크립트 실행

```bash
./deploy-koyeb.sh
```

2. Koyeb 웹 콘솔에서 배포 진행
   - https://app.koyeb.com 접속
   - GitHub 저장소 연결
   - 환경 변수 설정
   - 배포 시작

자세한 Koyeb 배포 가이드는 [`KOYEB_DEPLOYMENT.md`](./KOYEB_DEPLOYMENT.md) 파일을 참고하세요.

## API 엔드포인트

### REST API

- `GET /` - 서버 상태 확인
- `GET /health` - 헬스 체크
- `GET /status` - 인식 상태 및 통계
- `POST /process-keypoints` - 키포인트 데이터 처리
- `POST /recognize` - 수어 인식 실행
- `POST /clear` - 수집된 키포인트 초기화
- `POST /camera/flip` - 카메라 플립 설정
- `GET /camera/flip` - 카메라 플립 상태 조회

### WebSocket

- `WS /ws` - 실시간 키포인트 처리 및 인식

#### WebSocket 메시지 형식

**키포인트 추가:**

```json
{
  "action": "add_keypoints",
  "keypoints": [[x1, y1, x2, y2, ...], ...]
}
```

**인식 요청:**

```json
{
  "action": "recognize"
}
```

**데이터 초기화:**

```json
{
  "action": "clear"
}
```

**카메라 플립 설정:**

```json
{
  "action": "set_camera_flip",
  "flip": true
}
```

## 설정

### 환경변수

- `PYTHONPATH`: Python 모듈 경로 (기본값: `/app`)
- `PYTHONUNBUFFERED`: Python 출력 버퍼링 비활성화

### 설정 파일

`configs/default.yaml`:

```yaml
epochs: 300
num_classes: 7
ckpt_name: ckpts/epoch300_6words.ckpt
```

## 모델 파일

프로젝트 실행을 위해 다음 파일들이 필요합니다:

- `ckpts/openvino_ir/model.xml` - OpenVINO 모델 정의
- `ckpts/openvino_ir/model.bin` - OpenVINO 모델 가중치

## 개발

### 의존성 관리

이 프로젝트는 `pyproject.toml`과 `requirements.txt`를 사용합니다.

새로운 의존성 추가:

```bash
pip install <package>
pip freeze > requirements.txt
```

### 로깅

애플리케이션은 Python의 표준 logging 모듈을 사용합니다. 로그 레벨은 INFO로 설정되어 있습니다.

## 트러블슈팅

### 일반적인 문제

1. **모델 파일이 없음**

   - `ckpts/openvino_ir/` 디렉토리에 `model.xml`과 `model.bin` 파일이 있는지 확인

2. **의존성 설치 실패**

   - 시스템 패키지 설치: `apt-get install python3-dev libgl1-mesa-glx`

3. **Docker 빌드 실패**
   - Docker 버전 확인: `docker --version`
   - 충분한 디스크 공간 확인

### Docker 관련 명령어

```bash
# 컨테이너 로그 확인
docker-compose logs -f

# 컨테이너 내부 접속
docker-compose exec signgpt-server bash

# 컨테이너 재시작
docker-compose restart

# 컨테이너 중지 및 제거
docker-compose down
```

## 라이센스

이 프로젝트의 라이센스 정보를 여기에 추가하세요.

## 기여

프로젝트에 기여하고 싶으시다면 이슈를 생성하거나 풀 리퀘스트를 제출해 주세요.
