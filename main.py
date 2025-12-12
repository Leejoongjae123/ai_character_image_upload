from fastapi import FastAPI, File, UploadFile, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from typing import Optional, List
import asyncio
import aiohttp
import math
from mangum import Mangum
from PIL import Image
import io

# FastAPI 앱 생성
app = FastAPI(
    title="Image Upload Service",
    description="이미지 압축 후 업로드 서비스",
    version="1.0.0"
)

# CORS 설정
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Lambda 배포용 핸들러
handler = Mangum(app)

# 상수 정의
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5MB 최대 파일 크기
COMPRESSION_QUALITY = 85  # JPEG 압축 품질 (1-100)
MAX_DIMENSION = 2048  # 최대 이미지 크기 (픽셀)

@app.get("/")
async def root():
    """헬스체크 엔드포인트"""
    return {"message": "Image Upload Service is running"}

def compress_image(image_data: bytes, content_type: str, filename: str) -> tuple[bytes, str]:
    """
    이미지를 압축하여 5MB 이하로 만듭니다.
    
    Args:
        image_data: 원본 이미지 데이터
        content_type: 원본 콘텐츠 타입
        filename: 파일명
    
    Returns:
        압축된 이미지 데이터와 콘텐츠 타입
    """
    try:
        # PIL Image로 변환
        image = Image.open(io.BytesIO(image_data))
        
        # RGBA를 RGB로 변환 (JPEG는 투명도 지원 안함)
        if image.mode in ('RGBA', 'LA', 'P'):
            # 흰색 배경으로 변환
            background = Image.new('RGB', image.size, (255, 255, 255))
            if image.mode == 'P':
                image = image.convert('RGBA')
            background.paste(image, mask=image.split()[-1] if image.mode in ('RGBA', 'LA') else None)
            image = background
        elif image.mode != 'RGB':
            image = image.convert('RGB')
        
        # 이미지 크기 조정 (너무 큰 경우)
        width, height = image.size
        if width > MAX_DIMENSION or height > MAX_DIMENSION:
            # 비율 유지하면서 크기 조정
            ratio = min(MAX_DIMENSION / width, MAX_DIMENSION / height)
            new_width = int(width * ratio)
            new_height = int(height * ratio)
            image = image.resize((new_width, new_height), Image.Resampling.LANCZOS)
            print(f'이미지 크기 조정: {width}x{height} -> {new_width}x{new_height}')
        
        # 압축 품질을 조정하면서 5MB 이하로 만들기
        quality = COMPRESSION_QUALITY
        while quality > 10:
            output = io.BytesIO()
            image.save(output, format='JPEG', quality=quality, optimize=True)
            compressed_data = output.getvalue()
            
            if len(compressed_data) <= MAX_FILE_SIZE:
                print(f'이미지 압축 완료: {len(image_data)} bytes -> {len(compressed_data)} bytes (품질: {quality})')
                return compressed_data, 'image/jpeg'
            
            quality -= 10
            print(f'품질 {quality + 10}로 압축했지만 여전히 큼 ({len(compressed_data)} bytes), 품질을 {quality}로 낮춤')
        
        # 최종적으로 품질 10으로도 안되면 더 작게 리사이즈
        if len(compressed_data) > MAX_FILE_SIZE:
            print('품질 10으로도 크기가 큼, 이미지 크기를 더 줄임')
            current_width, current_height = image.size
            scale_factor = 0.8
            
            while len(compressed_data) > MAX_FILE_SIZE and scale_factor > 0.1:
                new_width = int(current_width * scale_factor)
                new_height = int(current_height * scale_factor)
                resized_image = image.resize((new_width, new_height), Image.Resampling.LANCZOS)
                
                output = io.BytesIO()
                resized_image.save(output, format='JPEG', quality=10, optimize=True)
                compressed_data = output.getvalue()
                
                scale_factor -= 0.1
                print(f'이미지 크기 재조정: {new_width}x{new_height}, 파일 크기: {len(compressed_data)} bytes')
        
        return compressed_data, 'image/jpeg'
        
    except Exception as e:
        print(f'이미지 압축 에러: {str(e)}')
        # 압축 실패 시 원본 반환 (5MB 이하인 경우만)
        if len(image_data) <= MAX_FILE_SIZE:
            return image_data, content_type
        else:
            raise HTTPException(status_code=400, detail="이미지 압축에 실패했고 원본 파일이 너무 큽니다.")

@app.post("/upload-with-presigned")
async def upload_with_presigned(
    file: UploadFile = File(...),
    uploadUrl: str = Form(...)
):
    """
    이미지를 압축한 후 Presigned URL을 이용해서 단일 업로드하는 엔드포인트
    
    Args:
        file: 업로드할 파일
        uploadUrl: S3 presigned URL
    
    Returns:
        업로드 결과
    """
    print('업로드 요청 시작')
    
    # 파일 정보 로깅
    file_info = {
        "hasFile": file is not None,
        "fileSize": file.size if hasattr(file, 'size') else "unknown",
        "fileType": file.content_type,
        "hasUploadUrl": uploadUrl is not None,
        "uploadUrlLength": len(uploadUrl) if uploadUrl else 0
    }
    print('FormData 파싱 완료:', file_info)
    
    if not file or not uploadUrl:
        print('필수 데이터 누락:', {"hasFile": file is not None, "hasUploadUrl": uploadUrl is not None})
        return JSONResponse(
            status_code=400,
            content={
                "success": False,
                "error": "파일 또는 업로드 URL이 제공되지 않았습니다."
            }
        )
    
    try:
        # 파일을 bytes로 변환
        print('파일을 bytes로 변환 시작')
        file_content = await file.read()
        original_size = len(file_content)
        print(f'bytes 변환 완료, 원본 크기: {original_size} bytes')
        
        # 이미지 파일인지 확인
        if not file.content_type or not file.content_type.startswith('image/'):
            return JSONResponse(
                status_code=400,
                content={
                    "success": False,
                    "error": "이미지 파일만 업로드 가능합니다."
                }
            )
        
        # 이미지 압축 (5MB 이하로)
        if original_size > MAX_FILE_SIZE:
            print(f'파일이 {MAX_FILE_SIZE / 1024 / 1024}MB보다 큼, 압축 시작')
            compressed_content, compressed_content_type = compress_image(
                file_content, 
                file.content_type, 
                file.filename
            )
            final_content = compressed_content
            final_content_type = compressed_content_type
            print(f'압축 완료: {original_size} -> {len(final_content)} bytes')
        else:
            print('파일 크기가 적절함, 압축 생략')
            final_content = file_content
            final_content_type = file.content_type
        
        # 단일 업로드 실행
        print('단일 업로드를 시작합니다.')
        return await upload_single(final_content, uploadUrl, final_content_type)
        
    except Exception as e:
        print('업로드 API 에러:', str(e))
        return JSONResponse(
            status_code=500,
            content={
                "success": False,
                "error": f"서버 오류가 발생했습니다: {str(e)}"
            }
        )

async def upload_single(file_content: bytes, upload_url: str, content_type: str):
    """단일 파일 업로드"""
    file_size = len(file_content)
    
    # presigned URL에 직접 PUT 요청
    print('presigned URL로 업로드 시작:', upload_url[:50] + '...')
    
    # 헤더를 단순화 - Content-Type과 Content-Length만 설정
    headers = {
        'Content-Type': content_type or 'application/octet-stream',
        'Content-Length': str(file_size),
    }
    
    # aiohttp를 사용해서 비동기 업로드
    timeout = aiohttp.ClientTimeout(total=300.0)  # 5분 타임아웃
    
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.put(
            upload_url,
            data=file_content,
            headers=headers
        ) as upload_response:
            response_status = upload_response.status
            response_text = await upload_response.text()
            
            print('업로드 응답:', {
                "status": response_status,
                "statusText": upload_response.reason,
                "ok": response_status in [200, 201, 204]
            })
    
    if response_status not in [200, 201, 204]:
        error_text = response_text[:200] if response_text else "No error details"
        print('업로드 실패 상세:', {
            "status": response_status,
            "statusText": upload_response.reason,
            "errorText": error_text
        })
        
        return JSONResponse(
            status_code=500,
            content={
                "success": False,
                "error": f"업로드 실패: {response_status} - {error_text}"
            }
        )
    
    print('업로드 성공')
    return JSONResponse(
        status_code=200,
        content={
            "success": True,
            "message": "업로드 완료",
            "status": response_status,
            "upload_type": "single",
            "file_size": file_size
        }
    )

@app.post("/upload-with-presigned-retry")
async def upload_with_presigned_retry(
    file: UploadFile = File(...),
    uploadUrl: str = Form(...),
    max_retries: int = Form(default=3)
):
    """
    재시도 로직이 포함된 업로드 엔드포인트
    
    Args:
        file: 업로드할 파일
        uploadUrl: S3 presigned URL
        max_retries: 최대 재시도 횟수
    
    Returns:
        업로드 결과
    """
    print('재시도 업로드 요청 시작')
    last_error = None
    
    for attempt in range(max_retries + 1):
        try:
            print(f"업로드 시도 {attempt + 1}/{max_retries + 1}")
            
            # 파일 포인터를 처음으로 되돌리기
            await file.seek(0)
            
            # 기본 업로드 엔드포인트 호출
            result = await upload_with_presigned(file, uploadUrl)
            
            # 성공하면 결과 반환
            if result.status_code == 200:
                print(f"업로드 성공 (시도 {attempt + 1})")
                return result
            else:
                last_error = f"업로드 실패: {result.status_code}"
                print(f"업로드 실패 (시도 {attempt + 1}): {last_error}")
                
        except Exception as e:
            last_error = str(e)
            print(f"업로드 에러 (시도 {attempt + 1}): {last_error}")
        
        # 마지막 시도가 아니면 잠시 대기
        if attempt < max_retries:
            wait_time = 2 ** attempt  # 지수 백오프: 1초, 2초, 4초...
            print(f"{wait_time}초 후 재시도...")
            await asyncio.sleep(wait_time)
    
    # 모든 시도 실패
    print(f"모든 업로드 시도 실패. 마지막 에러: {last_error}")
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "error": f"모든 업로드 시도 실패 ({max_retries + 1}회). 마지막 에러: {last_error}"
        }
    )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000) 