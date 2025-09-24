# Koyeb 배포 가이드

이 가이드는 SignGPT Detection Server를 Koyeb 클라우드 플랫폼에 배포하는 방법을 설명합니다.

## 사전 준비

1. **Koyeb 계정 생성**

   - https://app.koyeb.com 에서 계정 생성
   - GitHub 계정으로 연동 권장

2. **Docker Hub 계정** (선택사항)
   - Docker 이미지를 미리 빌드하여 배포하려는 경우

## 배포 방법

### 방법 1: GitHub Repository를 통한 자동 배포 (권장)

1. **GitHub Repository 준비**

   ```bash
   git add .
   git commit -m "Add Koyeb deployment configuration"
   git push origin main
   ```

2. **Koyeb에서 앱 생성**

   - Koyeb 대시보드에서 "Create App" 클릭
   - "GitHub" 선택
   - 저장소 선택 및 연결

3. **빌드 설정**

   - Build method: `Docker`
   - Dockerfile path: `Dockerfile`
   - Build context: `/` (루트)

4. **Run Command 옵션**

   Dockerfile에 두 가지 실행 방법이 제공됩니다:
   
   **옵션 1 (기본값 - 권장): 직접 uvicorn 실행**
   ```bash
   python -m uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}
   ```
   - 빠른 시작
   - 프로덕션 환경에 최적화
   - 메모리 사용량 적음
   
   **옵션 2: start_server.py 사용**
   ```bash
   python start_server.py
   ```
   - 의존성 자동 검사
   - 모델 파일 존재 확인
   - 개발 환경에 유용
   
   Koyeb에서 다른 run command를 사용하려면 Dockerfile을 수정하거나, Koyeb 설정에서 "Override run command"를 체크하고 원하는 명령어를 입력하세요.

5. **환경 변수 설정**

   ```
   PORT=8000
   PYTHONPATH=/app
   PYTHONUNBUFFERED=1
   ```

6. **서비스 설정**
   - Instance type: `Nano` (개발용) 또는 `Micro` (프로덕션용)
   - Region: 가장 가까운 지역 선택
   - Health check path: `/health`

### 방법 2: Docker Hub를 통한 배포

1. **Docker 이미지 빌드 및 푸시**

   ```bash
   # 이미지 빌드
   docker build -t your-username/signgpt-detect-server .

   # Docker Hub에 푸시
   docker push your-username/signgpt-detect-server
   ```

2. **Koyeb에서 앱 생성**
   - "Create App" → "Docker" 선택
   - Docker image: `your-username/signgpt-detect-server:latest`

## 중요한 고려사항

### 1. 모델 파일 처리

Koyeb은 파일 시스템이 임시적이므로 모델 파일을 다음 중 하나의 방법으로 처리해야 합니다:

**옵션 A: Docker 이미지에 포함 (권장)**

```dockerfile
# Dockerfile에 추가
COPY ckpts/ /app/ckpts/
COPY configs/ /app/configs/
```

**옵션 B: 외부 스토리지 사용**

- AWS S3, Google Cloud Storage 등에 모델 파일 저장
- 앱 시작 시 다운로드하도록 수정

### 2. 메모리 및 CPU 최적화

```python
# app.py에 추가할 최적화 설정
import os

# Koyeb 환경 감지
if os.getenv('KOYEB_DEPLOYMENT'):
    # 메모리 사용량 최적화
    processor.max_buffer_size = 60  # 기본값의 절반
    processor.frame_skip_rate = 3   # 더 많은 프레임 스킵
```

### 3. 로깅 최적화

```python
# 프로덕션 환경에서 로그 레벨 조정
import logging
import os

if os.getenv('KOYEB_DEPLOYMENT'):
    logging.basicConfig(level=logging.WARNING)
else:
    logging.basicConfig(level=logging.INFO)
```

## 환경 변수 설정

Koyeb 대시보드에서 다음 환경 변수들을 설정하세요:

```bash
# 필수 환경 변수
PORT=8000
PYTHONPATH=/app
PYTHONUNBUFFERED=1

# 선택적 환경 변수
KOYEB_DEPLOYMENT=true
LOG_LEVEL=WARNING
MAX_BUFFER_SIZE=60
FRAME_SKIP_RATE=3
```

## 배포 후 확인

1. **헬스 체크**

   ```bash
   curl https://your-app.koyeb.app/health
   ```

2. **API 문서 확인**

   ```bash
   https://your-app.koyeb.app/docs
   ```

3. **WebSocket 연결 테스트**
   ```javascript
   const ws = new WebSocket("wss://your-app.koyeb.app/ws");
   ```

## 트러블슈팅

### 일반적인 문제들

1. **메모리 부족**

   - 인스턴스 타입을 더 큰 것으로 변경
   - `MAX_BUFFER_SIZE` 환경 변수로 메모리 사용량 제한

2. **빌드 시간 초과**

   - `.dockerignore` 파일로 불필요한 파일 제외
   - 멀티스테이지 빌드 사용 고려

3. **모델 파일 없음**

   - Docker 이미지에 모델 파일이 포함되었는지 확인
   - 외부 스토리지에서 다운로드하는 로직 추가

4. **포트 바인딩 오류**
   - `PORT` 환경 변수가 올바르게 설정되었는지 확인
   - Dockerfile의 `EXPOSE` 지시어 확인

### 로그 확인

```bash
# Koyeb CLI 설치 후
koyeb logs your-app-name --follow
```

## 성능 최적화

### 1. 이미지 크기 최적화

```dockerfile
# 멀티스테이지 빌드 예시
FROM python:3.11-slim as builder
WORKDIR /app
COPY requirements.txt .
RUN pip install --user -r requirements.txt

FROM python:3.11-slim
WORKDIR /app
COPY --from=builder /root/.local /root/.local
COPY . .
ENV PATH=/root/.local/bin:$PATH
```

### 2. 캐싱 최적화

- Docker 레이어 캐싱 활용
- 의존성 설치와 소스 코드 복사 분리
- `.dockerignore` 파일 최적화

## 비용 최적화

1. **적절한 인스턴스 선택**

   - 개발: Nano (512MB RAM, 0.1 vCPU)
   - 프로덕션: Micro (1GB RAM, 0.5 vCPU) 이상

2. **Auto-scaling 설정**

   - Min instances: 1
   - Max instances: 필요에 따라 조정

3. **Sleep 모드 활용**
   - 트래픽이 없을 때 자동으로 인스턴스 중지

## 보안 고려사항

1. **환경 변수로 민감한 정보 관리**
2. **CORS 설정 검토**
3. **API 키 또는 인증 시스템 구현 고려**

## 모니터링

1. **Koyeb 내장 모니터링 활용**
2. **헬스 체크 엔드포인트 모니터링**
3. **로그 기반 알림 설정**
