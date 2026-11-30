"""
OPA Rego policies and authorization evaluator for CVAT compliance.
"""

from .opa_evaluator import OPAEvaluator
from .permissions import HasOPAPermission

__all__ = ["HasOPAPermission", "OPAEvaluator"]
