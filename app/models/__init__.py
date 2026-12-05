"""SQLAlchemy models. 16 tables in 5 groups:

users            -> Department, User, StudentProfile, AuthSession
preprocessing    -> AudioRec, PreprocessingResults, FeatureVectors
detection        -> MLModel, DetectionResults
cases_management -> Complaint, CaseReport, CaseHistory, PriorityAlert, Notification
feedback         -> UserFeedback, ChatResponse
"""
from .cases_management import CaseHistory, CaseReport, Complaint, Notification, PriorityAlert
from .detection import DetectionResults, MLModel
from .feedback import ChatResponse, UserFeedback
from .preprocessing import AudioRec, FeatureVectors, PreprocessingResults
from .users import AuthSession, Department, StudentProfile, User

__all__ = [
    "Department", "User", "StudentProfile", "AuthSession",
    "AudioRec", "PreprocessingResults", "FeatureVectors",
    "MLModel", "DetectionResults",
    "Complaint", "CaseReport", "CaseHistory", "PriorityAlert", "Notification",
    "UserFeedback", "ChatResponse",
]
