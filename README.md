# Image Upload Service

FastAPI 기반의 이미지 압축 및 업로드 서비스입니다. S3 Presigned URL을 사용하여 이미지를 안전하게 업로드하고, 자동으로 이미지를 압축하여 최적화된 파일 크기로 저장합니다.

## 주요 기능

- 🖼️ **자동 이미지 압축**: 5MB 이하로 자동 압축
- 📤 **S3 Presigned URL 업로드**: 안전한 직접 업로드
- 🔄 **재시도 로직**: 업로드 실패 시 자동 재시도
- 🌐 **CORS 지원**: 웹 브라우저에서 직접 호출 가능
- ☁️ **AWS Lambda 지원**: Mangum을 사용한 서버리스 배포

## 설치 및 실행

### 1. 의존성 설치

```bash
pip install -r requirements.txt
```

### 2. 로컬 실행

```bash
python main.py
```

서버는 `http://localhost:8000`에서 실행됩니다.

### 3. API 문서 확인

- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

## API 엔드포인트

### 1. 헬스체크

**GET** `/`

서비스 상태를 확인합니다.

**응답 예시:**
```json
{
  "message": "Image Upload Service is running"
}
```

### 2. 기본 이미지 업로드

**POST** `/upload-with-presigned`

이미지를 압축한 후 S3 Presigned URL을 사용하여 업로드합니다.

**요청 파라미터:**
- `file` (UploadFile): 업로드할 이미지 파일
- `uploadUrl` (string): S3 Presigned URL

**요청 예시 (multipart/form-data):**
```bash
curl -X POST "http://localhost:8000/upload-with-presigned" \
     -F "file=@image.jpg" \
     -F "uploadUrl=https://bucket.s3.amazonaws.com/upload-url..."
```

**성공 응답:**
```json
{
  "success": true,
  "message": "업로드 완료",
  "status": 200,
  "upload_type": "single",
  "file_size": 1024000
}
```

**실패 응답:**
```json
{
  "success": false,
  "error": "에러 메시지"
}
```

### 3. 재시도 포함 이미지 업로드

**POST** `/upload-with-presigned-retry`

업로드 실패 시 자동으로 재시도하는 업로드 엔드포인트입니다.

**요청 파라미터:**
- `file` (UploadFile): 업로드할 이미지 파일
- `uploadUrl` (string): S3 Presigned URL
- `max_retries` (int, 옵션): 최대 재시도 횟수 (기본값: 3)

**요청 예시:**
```bash
curl -X POST "http://localhost:8000/upload-with-presigned-retry" \
     -F "file=@image.jpg" \
     -F "uploadUrl=https://bucket.s3.amazonaws.com/upload-url..." \
     -F "max_retries=5"
```

**응답 형식은 기본 업로드와 동일합니다.**

## 이미지 압축 기능

### 압축 설정

| 설정 | 값 | 설명 |
|------|-----|------|
| `MAX_FILE_SIZE` | 5MB | 최대 파일 크기 |
| `COMPRESSION_QUALITY` | 85 | 초기 JPEG 압축 품질 (1-100) |
| `MAX_DIMENSION` | 2048px | 최대 이미지 크기 (가로/세로) |

### 압축 프로세스

1. **형식 변환**: RGBA, LA, P 모드를 RGB로 변환
2. **크기 조정**: 2048px를 초과하는 이미지 리사이징
3. **품질 압축**: 85%부터 시작해서 10%까지 단계별 압축
4. **추가 리사이징**: 품질 10%로도 5MB를 초과하면 추가 크기 조정

### 지원 이미지 형식

- JPEG
- PNG (투명도는 흰색 배경으로 변환)
- GIF
- BMP
- WebP
- 기타 PIL이 지원하는 형식

## 에러 코드

| HTTP 상태 코드 | 설명 |
|----------------|------|
| 200 | 업로드 성공 |
| 400 | 잘못된 요청 (파일 형식 오류, 필수 파라미터 누락) |
| 500 | 서버 내부 오류 (압축 실패, 업로드 실패) |

## 배포

### AWS Lambda 배포

이 서비스는 Mangum을 사용하여 AWS Lambda에 배포할 수 있습니다.

```python
from mangum import Mangum
handler = Mangum(app)
```

### Docker 배포

```dockerfile
FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY main.py .

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

## 환경 변수

현재 버전에서는 별도의 환경 변수가 필요하지 않지만, 다음과 같은 설정을 환경 변수로 관리할 수 있습니다:

```bash
MAX_FILE_SIZE=5242880  # 5MB in bytes
COMPRESSION_QUALITY=85
MAX_DIMENSION=2048
```

## 로그 및 모니터링

서비스는 상세한 로그를 제공합니다:

- 파일 업로드 시작/완료
- 이미지 압축 과정
- 업로드 진행 상황
- 에러 발생 시 상세 정보

로그 예시:
```
업로드 요청 시작
FormData 파싱 완료: {'hasFile': True, 'fileSize': 2048000, 'fileType': 'image/jpeg', 'hasUploadUrl': True, 'uploadUrlLength': 200}
파일이 5.0MB보다 큼, 압축 시작
이미지 압축 완료: 2048000 bytes -> 512000 bytes (품질: 75)
업로드 성공
```

## 성능 특징

- **비동기 처리**: FastAPI의 async/await 사용
- **메모리 효율성**: 스트리밍 방식으로 대용량 파일 처리
- **재시도 메커니즘**: 지수 백오프를 사용한 안정적인 재시도

## 제한사항

- 최대 업로드 파일 크기: 5MB (압축 후)
- 지원 파일 형식: 이미지 파일만
- 타임아웃: 업로드 요청당 5분
- 최대 재시도 횟수: 설정 가능 (기본 3회)

## 라이선스

이 프로젝트는 MIT 라이선스를 따릅니다.

## 기여하기

1. Fork this repository
2. Create your feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add some amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## 문의사항

서비스 관련 문의사항이나 버그 리포트는 이슈를 생성해 주세요.