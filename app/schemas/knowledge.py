from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class CategoryCreate(BaseModel):
    parent_id: int = Field(default=0, ge=0)
    name: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=1, max_length=64)
    sort: int = 0
    status: int = 1


class CategoryUpdate(BaseModel):
    parent_id: int | None = Field(default=None, ge=0)
    name: str | None = Field(default=None, min_length=1, max_length=128)
    code: str | None = Field(default=None, min_length=1, max_length=64)
    sort: int | None = None
    status: int | None = None


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    parent_id: int
    name: str
    code: str
    sort: int
    status: int
    create_time: datetime
    update_time: datetime


class DocumentCreate(BaseModel):
    category_id: int = Field(default=0, ge=0)
    title: str = Field(min_length=1, max_length=255)
    source_type: int = 1
    file_type: str | None = Field(default=None, max_length=32)
    file_url: str | None = Field(default=None, max_length=512)
    file_size: int | None = Field(default=None, ge=0)
    content: str | None = None
    version: str = Field(default="1.0", min_length=1, max_length=32)
    effective_date: date | None = None
    audience: str = Field(default="student,teacher", min_length=1, max_length=64)
    building_scope: list | None = None
    index_status: int = Field(default=0, ge=0, le=3)
    chunk_count: int = Field(default=0, ge=0)
    last_index_time: datetime | None = None
    index_error: str | None = Field(default=None, max_length=500)
    status: int = 1


class DocumentUpdate(BaseModel):
    category_id: int | None = Field(default=None, ge=0)
    title: str | None = Field(default=None, min_length=1, max_length=255)
    source_type: int | None = None
    file_type: str | None = Field(default=None, max_length=32)
    file_url: str | None = Field(default=None, max_length=512)
    file_size: int | None = Field(default=None, ge=0)
    content: str | None = None
    version: str | None = Field(default=None, min_length=1, max_length=32)
    effective_date: date | None = None
    audience: str | None = Field(default=None, min_length=1, max_length=64)
    building_scope: list | None = None
    index_status: int | None = Field(default=None, ge=0, le=3)
    chunk_count: int | None = Field(default=None, ge=0)
    last_index_time: datetime | None = None
    index_error: str | None = Field(default=None, max_length=500)
    status: int | None = None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category_id: int
    title: str
    source_type: int
    file_type: str | None
    file_url: str | None
    file_size: int | None
    content: str | None
    version: str
    effective_date: date | None
    audience: str
    building_scope: list | None
    index_status: int
    chunk_count: int
    last_index_time: datetime | None
    index_error: str | None
    status: int
    uploader_id: int | None
    create_by: int | None
    update_by: int | None
    create_time: datetime
    update_time: datetime


class ChunkCreate(BaseModel):
    chunk_index: int = Field(ge=0)
    content: str = Field(min_length=1)
    token_count: int | None = Field(default=None, ge=0)
    char_count: int | None = Field(default=None, ge=0)
    vector_id: str | None = Field(default=None, max_length=64)
    section_title: str | None = Field(default=None, max_length=255)
    page_no: int | None = Field(default=None, ge=0)
    audience: str | None = Field(default=None, max_length=64)
    status: int = 1


class ChunkUpdate(BaseModel):
    doc_id: int | None = Field(default=None, gt=0)
    chunk_index: int | None = Field(default=None, ge=0)
    content: str | None = Field(default=None, min_length=1)
    token_count: int | None = Field(default=None, ge=0)
    char_count: int | None = Field(default=None, ge=0)
    vector_id: str | None = Field(default=None, max_length=64)
    section_title: str | None = Field(default=None, max_length=255)
    page_no: int | None = Field(default=None, ge=0)
    audience: str | None = Field(default=None, max_length=64)
    status: int | None = None


class ChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    doc_id: int
    chunk_index: int
    content: str
    token_count: int | None
    char_count: int | None
    vector_id: str | None
    section_title: str | None
    page_no: int | None
    audience: str | None
    status: int
    create_time: datetime
    update_time: datetime


KbCategoryCreate = CategoryCreate
KbCategoryUpdate = CategoryUpdate
KbCategoryOut = CategoryOut
KbDocumentCreate = DocumentCreate
KbDocumentUpdate = DocumentUpdate
KbDocumentOut = DocumentOut
KbChunkCreate = ChunkCreate
KbChunkUpdate = ChunkUpdate
KbChunkOut = ChunkOut
