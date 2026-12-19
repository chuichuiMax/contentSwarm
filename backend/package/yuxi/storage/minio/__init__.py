"""
MinIO 存储模块
简化的对象存储功能
"""

# 导出核心功能
from .client import MinIOClient, StorageError, UploadResult, aupload_file_to_minio, get_minio_client, reset_storage_client
from .utils import (
    generate_unique_filename,
    get_file_size,
    public_storage_site_path,
    upload_image_to_minio,
    upload_building_news_media_to_minio,
    upload_unit_gallery_media_to_minio,
)

# 导出常用函数
__all__ = [
    # 核心功能
    "MinIOClient",
    "get_minio_client",
    "reset_storage_client",
    "aupload_file_to_minio",
    # 异常类
    "StorageError",
    "UploadResult",
    # 工具函数
    "get_file_size",
    "generate_unique_filename",
    "upload_image_to_minio",
    "upload_building_news_media_to_minio",
    "upload_unit_gallery_media_to_minio",
    "public_storage_site_path",
]
