import ast
import operator
from typing import Any, Callable, Dict, Optional

from backend.app.modules.gateway.executors.base import BaseToolExecutor


class PythonRegisteredExecutor(BaseToolExecutor):
    """Executes only functions explicitly registered in platform code."""

    _registry: Dict[str, Callable[..., Any]] = {}

    @classmethod
    def register(cls, name: str, func: Callable[..., Any]) -> None:
        cls._registry[name] = func

    def __init__(self):
        # Register standard built-in safe tools
        if "calculator" not in self._registry:
            self.register("calculator", self._safe_eval_math)

    @staticmethod
    def _safe_eval_math(expression: str) -> Dict[str, Any]:
        """Safely evaluates basic arithmetic expressions without eval()."""
        operators = {
            ast.Add: operator.add,
            ast.Sub: operator.sub,
            ast.Mult: operator.mul,
            ast.Div: operator.truediv,
            ast.FloorDiv: operator.floordiv,
            ast.Mod: operator.mod,
            ast.Pow: operator.pow,
            ast.USub: operator.neg,
            ast.UAdd: operator.pos,
        }

        def eval_node(node):
            if isinstance(node, ast.Constant):  # numbers
                if isinstance(node.value, (int, float)):
                    return node.value
                raise ValueError("Only numeric literals are allowed in expression")
            elif isinstance(node, ast.BinOp):
                op_type = type(node.op)
                if op_type in operators:
                    left = eval_node(node.left)
                    right = eval_node(node.right)
                    return operators[op_type](left, right)
                raise ValueError(f"Unsupported binary operator: {op_type}")
            elif isinstance(node, ast.UnaryOp):
                op_type = type(node.op)
                if op_type in operators:
                    return operators[op_type](eval_node(node.operand))
                raise ValueError(f"Unsupported unary operator: {op_type}")
            else:
                raise ValueError(f"Unsupported expression node: {type(node)}")

        try:
            tree = ast.parse(expression, mode="eval")
            res = eval_node(tree.body)
            return {"expression": expression, "result": res}
        except Exception as e:
            raise ValueError(f"Invalid math expression '{expression}': {e}")

    async def execute(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        config: Dict[str, Any],
        session_id: str,
        seed: int = 42,
    ) -> Any:
        func_name = config.get("function") or tool_name
        if func_name not in self._registry:
            raise ValueError(
                f"Function '{func_name}' is not registered in platform python_registered executor"
            )

        func = self._registry[func_name]
        res = func(**arguments)
        return res
