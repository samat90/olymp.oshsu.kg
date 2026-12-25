"""Parametrised questions of tests: every student gets their own numbers.

A "number" question may have parameters ("a from 2 to 9") written in its text as {a} and a formula for the answer
("a * b + 1"). The formula is read by a small safe calculator: numbers, the parameters, + - * / // % ** and a few
functions, nothing else of Python.
"""
import ast
import math
import operator
import random
import re

from django.utils.translation import gettext as _

NAME = re.compile(r'^[a-zA-Z]\w{0,9}$')
MAX_PARAMS = 6
MAX_POWER = 100
FUNCTIONS = {
    'abs': abs, 'round': round, 'min': min, 'max': max, 'sqrt': math.sqrt, 'floor': math.floor, 'ceil': math.ceil,
    'sin': math.sin, 'cos': math.cos, 'tan': math.tan, 'log': math.log, 'log10': math.log10, 'log2': math.log2,
    'exp': math.exp, 'gcd': math.gcd, 'factorial': math.factorial, 'pi': None,
}
CONSTANTS = {'pi': math.pi, 'e': math.e}
OPERATORS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
}


class FormulaError(Exception):
    pass


def _number(value):
    try:
        number = float(str(value).replace(',', '.'))
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def clean_params(raw):
    """{name: [low, high, step]}: integers or decimals, low <= high, step > 0; broken entries are dropped."""
    result = {}
    if not isinstance(raw, dict):
        return result
    for name, spec in raw.items():
        name = str(name).strip()
        if not NAME.match(name) or name in FUNCTIONS or name in CONSTANTS or len(result) >= MAX_PARAMS:
            continue
        if not isinstance(spec, (list, tuple)) or len(spec) < 2:
            continue
        low, high = _number(spec[0]), _number(spec[1])
        step = _number(spec[2]) if len(spec) > 2 else 1
        if low is None or high is None or step is None or step <= 0:
            continue
        if low > high:
            low, high = high, low
        if (high - low) / step > 100000:
            step = (high - low) / 100000
        result[name] = [_tidy(low), _tidy(high), _tidy(step)]
    return result


def _tidy(value):
    return int(value) if float(value).is_integer() else round(value, 6)


def _eval(node, names):
    if isinstance(node, ast.Expression):
        return _eval(node.body, names)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in names:
            return names[node.id]
        if node.id in CONSTANTS:
            return CONSTANTS[node.id]
        raise FormulaError(_('Неизвестное имя в формуле: %s') % node.id)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _eval(node.operand, names)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        left, right = _eval(node.left, names), _eval(node.right, names)
        if isinstance(node.op, ast.Pow) and (abs(right) > MAX_POWER or abs(left) > 1e6):
            raise FormulaError(_('Слишком большая степень'))
        try:
            return OPERATORS[type(node.op)](left, right)
        except ZeroDivisionError:
            raise FormulaError(_('Деление на ноль'))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and FUNCTIONS.get(node.func.id) and \
            not node.keywords:
        args = [_eval(arg, names) for arg in node.args]
        if node.func.id == 'factorial' and (len(args) != 1 or args[0] > 20 or args[0] < 0):
            raise FormulaError(_('Факториал: только от 0 до 20'))
        if node.func.id == 'gcd':
            args = [int(a) for a in args]
        try:
            return FUNCTIONS[node.func.id](*args)
        except (TypeError, ValueError, OverflowError):
            raise FormulaError(_('Ошибка в функции %s') % node.func.id)
    raise FormulaError(_('В формуле можно только числа, параметры, + - * / // % ** и функции'))


def evaluate(formula, values):
    try:
        tree = ast.parse(str(formula).replace('^', '**').replace(',', ',').strip(), mode='eval')
    except (SyntaxError, ValueError):
        raise FormulaError(_('Формула записана с ошибкой'))
    try:
        result = _eval(tree, values)
    except (OverflowError, RecursionError, MemoryError):
        raise FormulaError(_('Слишком большое число'))
    if isinstance(result, complex) or not math.isfinite(float(result)):
        raise FormulaError(_('Ответ формулы не число'))
    return float(result)


def formula_error(formula, params):
    """The message of what is wrong with the formula, or '' (checked with the lowest values of the parameters)."""
    try:
        evaluate(formula, {name: spec[0] for name, spec in params.items()})
        evaluate(formula, {name: spec[1] for name, spec in params.items()})
    except FormulaError as e:
        return str(e)
    return ''


def pick(params, seed):
    """Values of the parameters for one student: the same seed gives the same numbers."""
    rng = random.Random(seed)
    values = {}
    for name, (low, high, step) in sorted(params.items()):
        steps = int(round((high - low) / step))
        values[name] = _tidy(low + step * rng.randint(0, max(steps, 0)))
    return values


def substitute(text, values):
    """{a} in a text becomes the student's number."""
    if not text or not values:
        return text
    return re.sub(r'\{(\w{1,10})\}', lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), text)
