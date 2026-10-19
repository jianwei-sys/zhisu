from datetime import date
from pydantic import BaseModel, ConfigDict, Field

class CollegeBase(BaseModel):
    college_code: str = Field(min_length=1, max_length=32)
    college_name: str = Field(min_length=1, max_length=128)
    leader_id: int | None = None
    status: int = 1
class CollegeCreate(CollegeBase): pass
class CollegeUpdate(BaseModel):
    college_code: str | None = Field(default=None, max_length=32)
    college_name: str | None = Field(default=None, max_length=128)
    leader_id: int | None = None
    status: int | None = None
class CollegeOut(CollegeBase):
    model_config = ConfigDict(from_attributes=True)
    id: int

class ClassBase(BaseModel):
    college_id: int = Field(gt=0)
    class_code: str = Field(min_length=1, max_length=32)
    class_name: str = Field(min_length=1, max_length=128)
    grade: str | None = Field(default=None, max_length=16)
    advisor_id: int | None = None
    status: int = 1
class ClassCreate(ClassBase): pass
class ClassUpdate(BaseModel):
    college_id: int | None = None
    class_code: str | None = Field(default=None, max_length=32)
    class_name: str | None = Field(default=None, max_length=128)
    grade: str | None = None
    advisor_id: int | None = None
    status: int | None = None
class ClassOut(ClassBase):
    model_config = ConfigDict(from_attributes=True)
    id: int

class StudentBase(BaseModel):
    user_id: int = Field(gt=0)
    student_no: str = Field(min_length=1, max_length=32)
    id_card_no: str | None = None
    college_id: int | None = None
    class_id: int | None = None
    grade: str | None = None
    major: str | None = None
    enroll_date: date | None = None
    birthday: date | None = None
    political_status: str | None = None
    native_place: str | None = None
    address: str | None = None
    emergency_contact: str | None = None
    emergency_mobile: str | None = None
    dorm_status: int = 0
    remark: str | None = None
class StudentCreate(StudentBase): pass
class StudentUpdate(BaseModel):
    user_id: int | None = None
    student_no: str | None = None
    id_card_no: str | None = None
    college_id: int | None = None
    class_id: int | None = None
    grade: str | None = None
    major: str | None = None
    enroll_date: date | None = None
    birthday: date | None = None
    political_status: str | None = None
    native_place: str | None = None
    address: str | None = None
    emergency_contact: str | None = None
    emergency_mobile: str | None = None
    dorm_status: int | None = None
    remark: str | None = None
class StudentOut(StudentBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    create_by: int | None = None
    update_by: int | None = None

class TeacherBase(BaseModel):
    user_id: int = Field(gt=0)
    teacher_no: str = Field(min_length=1, max_length=32)
    college_id: int | None = None
    title: str | None = None
    department: str | None = None
    office_phone: str | None = None
    manage_buildings: list | None = None
    manage_classes: list | None = None
class TeacherCreate(TeacherBase): pass
class TeacherUpdate(BaseModel):
    user_id: int | None = None
    teacher_no: str | None = None
    college_id: int | None = None
    title: str | None = None
    department: str | None = None
    office_phone: str | None = None
    manage_buildings: list | None = None
    manage_classes: list | None = None
class TeacherOut(TeacherBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
