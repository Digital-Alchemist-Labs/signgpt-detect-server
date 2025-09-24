#!/bin/bash

# Koyeb 배포 스크립트
# 사용법: ./deploy-koyeb.sh [app-name]

set -e

APP_NAME=${1:-"signgpt-detect-server"}
DOCKER_IMAGE_NAME="signgpt-detect-server"

echo "🚀 Koyeb 배포 시작..."
echo "앱 이름: $APP_NAME"

# 1. Docker 이미지 빌드 (선택사항)
echo "📦 Docker 이미지 빌드 중..."
docker build -t $DOCKER_IMAGE_NAME .

echo "✅ Docker 이미지 빌드 완료"

# 2. Git 커밋 및 푸시 (GitHub 배포용)
echo "📤 Git 변경사항 커밋 및 푸시..."
git add .
git commit -m "Deploy to Koyeb: $(date)" || echo "변경사항이 없거나 이미 커밋됨"
git push origin main || echo "푸시 실패 - 수동으로 확인 필요"

echo "✅ Git 푸시 완료"

# 3. 배포 안내
echo ""
echo "🎯 다음 단계를 Koyeb 웹 콘솔에서 진행하세요:"
echo "1. https://app.koyeb.com 접속"
echo "2. 'Create App' 클릭"
echo "3. GitHub 저장소 연결"
echo "4. 다음 환경 변수 설정:"
echo ""
echo "   PORT=8000"
echo "   PYTHONPATH=/app"
echo "   PYTHONUNBUFFERED=1"
echo "   KOYEB_DEPLOYMENT=true"
echo "   LOG_LEVEL=WARNING"
echo "   MAX_BUFFER_SIZE=60"
echo "   FRAME_SKIP_RATE=3"
echo "   RECOGNITION_INTERVAL=1.5"
echo "   MIN_FRAMES_REQUIRED=25"
echo ""
echo "5. Health check path: /health"
echo "6. 배포 시작"
echo ""
echo "📋 자세한 배포 가이드는 KOYEB_DEPLOYMENT.md 파일을 참고하세요."
echo ""
echo "🔗 배포 후 확인할 엔드포인트:"
echo "   - Health: https://your-app.koyeb.app/health"
echo "   - API Docs: https://your-app.koyeb.app/docs"
echo ""
echo "✨ 배포 준비 완료!"
