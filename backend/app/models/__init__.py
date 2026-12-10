"""Database models for the Savexa business domains."""

from app.db.base import Base, TimestampMixin
from app.models.audit import AuditLog
from app.models.auth import (
    OneTimeToken,
    Permission,
    RefreshToken,
    Role,
    RolePermission,
    User,
    UserRole,
)
from app.models.blog import BlogCategory, BlogPost, PostTag, Tag
from app.models.inquiries import Inquiry, InquiryAttachment, InquiryNote, InquiryStatusHistory
from app.models.media import MediaAsset
from app.models.people import TeamMember, Testimonial
from app.models.products import Product, ProductFeature, ProductMedia, ProductTechnology
from app.models.projects import (
    CaseStudy,
    CaseStudyMedia,
    CaseStudyRelatedProject,
    CaseStudyResult,
    Project,
    ProjectMedia,
    ProjectPoint,
    ProjectTechnology,
)
from app.models.services import Service, ServicePoint, ServiceTechnology
from app.models.settings import SiteSetting
from app.models.taxonomy import ProjectCategory, Technology
from app.models.updates import Milestone, Update

__all__ = [
    "AuditLog",
    "Base",
    "BlogCategory",
    "BlogPost",
    "CaseStudy",
    "CaseStudyMedia",
    "CaseStudyRelatedProject",
    "CaseStudyResult",
    "Inquiry",
    "InquiryAttachment",
    "InquiryNote",
    "InquiryStatusHistory",
    "MediaAsset",
    "Milestone",
    "OneTimeToken",
    "Permission",
    "PostTag",
    "Product",
    "ProductFeature",
    "ProductMedia",
    "ProductTechnology",
    "Project",
    "ProjectCategory",
    "ProjectMedia",
    "ProjectPoint",
    "ProjectTechnology",
    "RefreshToken",
    "Role",
    "RolePermission",
    "Service",
    "ServicePoint",
    "ServiceTechnology",
    "SiteSetting",
    "Tag",
    "TeamMember",
    "Technology",
    "Testimonial",
    "TimestampMixin",
    "Update",
    "User",
    "UserRole",
]
