"""Import every model so Alembic and the metadata see the full schema."""

from app.models.activity import ActivityLog
from app.models.ai import AIGeneration, AIPromptVersion, LLMSetting, UserAIKey
from app.models.automation import (
    AutomationResult,
    AutomationRun,
    AutomationScript,
    AutomationScriptVersion,
    ExploreAction,
    ExploreSession,
    TestEnvironment,
)
from app.models.collab import (
    Assignment,
    CIToken,
    Comment,
    GitHubConnection,
    GitHubPush,
    ImpactAnalysis,
    Notification,
)
from app.models.context import ContextChunk
from app.models.design import DesignComponent, DesignScreen, FigmaConnection, FigmaFile
from app.models.document import DocumentExtraction, DocumentVersion, UploadedDocument
from app.models.job import Job
from app.models.project import Module, ModuleConnection, Project, ProjectMember, Role
from app.models.qa import Attachment, BugReport, Gap, GapAnalysis, TestCase, TestCaseVersion, TestSuite
from app.models.requirement import KeyCounter, Requirement, RequirementVersion
from app.models.user import ConnectorToken, RefreshToken, User

__all__ = [
    "Assignment",
    "CIToken",
    "Comment",
    "ConnectorToken",
    "GitHubConnection",
    "GitHubPush",
    "ImpactAnalysis",
    "Notification",
    "AutomationResult",
    "AutomationRun",
    "AutomationScript",
    "AutomationScriptVersion",
    "ExploreAction",
    "ExploreSession",
    "TestEnvironment",
    "Attachment",
    "BugReport",
    "DesignComponent",
    "DesignScreen",
    "FigmaConnection",
    "FigmaFile",
    "Gap",
    "GapAnalysis",
    "TestCase",
    "TestCaseVersion",
    "TestSuite",
    "AIGeneration",
    "AIPromptVersion",
    "LLMSetting",
    "UserAIKey",
    "ActivityLog",
    "ContextChunk",
    "DocumentExtraction",
    "DocumentVersion",
    "Job",
    "KeyCounter",
    "Module",
    "ModuleConnection",
    "Project",
    "ProjectMember",
    "RefreshToken",
    "Requirement",
    "RequirementVersion",
    "Role",
    "UploadedDocument",
    "User",
]
