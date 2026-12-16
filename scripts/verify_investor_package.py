"""Verify the generated deck and the limited Excel formula subset used by the model."""

from functools import lru_cache
from math import isclose
from pathlib import Path
from typing import ClassVar

from build_investor_financials import INPUTS, OUT, SCENARIOS, simulate
from openpyxl import load_workbook
from openpyxl.formula.tokenizer import Tokenizer
from openpyxl.utils.cell import range_boundaries
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]


class Parser:
    """Parse the arithmetic and functions used in this workbook without eval."""

    precedence: ClassVar[dict[str, int]] = {
        "=": 1, "<": 1, ">": 1, "<=": 1, ">=": 1, "<>": 1,
        "+": 2, "-": 2, "*": 3, "/": 3, "^": 4,
    }

    def __init__(self, formula):
        self.tokens = [t for t in Tokenizer(formula).items if t.type != "WSPACE"]
        self.i = 0

    def pop(self):
        token = self.tokens[self.i]
        self.i += 1
        return token

    def expression(self, minimum=0):
        t = self.pop()
        if t.type == "OPERATOR-PREFIX":
            node = ("unary", t.value, self.expression(5))
        elif t.type == "OPERAND":
            node = ("operand", t.subtype, t.value)
        elif t.type in ("FUNC", "PAREN") and t.subtype == "OPEN":
            args = [self.expression()]
            while self.i < len(self.tokens) and self.tokens[self.i].type == "SEP":
                self.pop()
                args.append(self.expression())
            end = self.pop()
            assert end.subtype == "CLOSE"
            node = ("call", t.value[:-1].upper(), args) if t.type == "FUNC" else args[0]
        else:
            raise ValueError(f"Unexpected token {t.value}")
        while self.i < len(self.tokens):
            t = self.tokens[self.i]
            if t.type != "OPERATOR-INFIX" or self.precedence[t.value] < minimum:
                break
            self.pop()
            p = self.precedence[t.value]
            node = ("binary", t.value, node, self.expression(p if t.value == "^" else p + 1))
        return node


class Calculator:
    def __init__(self, book):
        self.book = book
        self.active = set()
        self.cell = lru_cache(maxsize=None)(self._cell)

    def _cell(self, sheet, address):
        address = address.replace("$", "")
        key = (sheet, address)
        if key in self.active:
            raise ValueError(f"Circular reference {key}")
        self.active.add(key)
        try:
            value = self.book[sheet][address].value
            if isinstance(value, str) and value.startswith("="):
                parser = Parser(value)
                tree = parser.expression()
                assert parser.i == len(parser.tokens), (key, value)
                return self.calculate(tree, sheet)
            return value
        finally:
            self.active.remove(key)

    def reference(self, value, sheet):
        if "!" in value:
            sheet, value = value.split("!", 1)
            sheet = sheet.strip("'")
        value = value.replace("$", "")
        if ":" not in value:
            return self.cell(sheet, value)
        min_col, min_row, max_col, max_row = range_boundaries(value)
        return [self.cell(sheet, self.book[sheet].cell(row, col).coordinate)
                for row in range(min_row, max_row + 1) for col in range(min_col, max_col + 1)]

    def calculate(self, node, sheet):
        kind = node[0]
        if kind == "operand":
            _, subtype, value = node
            if subtype == "NUMBER":
                return float(value)
            if subtype == "TEXT":
                return value[1:-1].replace('""', '"')
            if subtype == "RANGE":
                return self.reference(value, sheet)
            raise ValueError(subtype)
        if kind == "unary":
            value = self.calculate(node[2], sheet)
            return -value if node[1] == "-" else value
        if kind == "binary":
            op, a, b = node[1], self.calculate(node[2], sheet), self.calculate(node[3], sheet)
            operations = {
                "+": lambda: a+b, "-": lambda: a-b, "*": lambda: a*b, "/": lambda: a/b,
                "^": lambda: a**b, "=": lambda: a == b, "<": lambda: a < b,
                ">": lambda: a > b, "<=": lambda: a <= b, ">=": lambda: a >= b, "<>": lambda: a != b,
            }
            return operations[op]()
        _, name, args = node
        if name == "IF":
            return self.calculate(args[1] if self.calculate(args[0], sheet) else args[2], sheet)
        if name == "IFERROR":
            try:
                return self.calculate(args[0], sheet)
            except ZeroDivisionError:
                return self.calculate(args[1], sheet)
        values = [self.calculate(a, sheet) for a in args]
        flat = [item for value in values for item in (value if isinstance(value, list) else [value])]
        if name == "SUM":
            return sum(flat)
        if name == "MIN":
            return min(flat)
        if name == "MAX":
            return max(flat)
        if name == "SUMPRODUCT":
            return sum(a*b for a, b in zip(values[0], values[1], strict=True))
        if name == "COUNTIF":
            return values[0].count(values[1])
        if name == "MATCH":
            return values[1].index(values[0]) + 1
        raise ValueError(f"Unsupported function {name}")


def main():
    book = load_workbook(OUT)
    calc = Calculator(book)
    formulas = 0
    for sheet in book:
        for row in sheet:
            for cell in row:
                if cell.data_type == "f":
                    calc.cell(sheet.title, cell.coordinate)
                    formulas += 1
    from openpyxl.utils import get_column_letter

    for index, name in enumerate(SCENARIOS):
        expected = simulate(index)
        for month, record in enumerate(expected, 2):
            col = get_column_letter(month)
            for row, metric in ((4, "free"), (5, "paid"), (10, "revenue"), (16, "direct"),
                                (23, "cash_flow"), (25, "cash"), (26, "cumulative")):
                actual = calc.cell(name, f"{col}{row}")
                assert isclose(actual, record[metric], rel_tol=1e-9, abs_tol=1e-6), (name, month, metric)
    # Exercise the optional usage revenue path without modifying the saved workbook.
    original = INPUTS[12]
    try:
        INPUTS[12] = (original[0], 0, 1, 0)
        book["Inputs"]["C14"] = 1
        usage_calc = Calculator(book)
        for month, record in enumerate(simulate(1), 2):
            col = get_column_letter(month)
            assert isclose(usage_calc.cell("Base", f"{col}10"), record["revenue"], rel_tol=1e-9)
            assert isclose(usage_calc.cell("Base", f"{col}23"), record["cash_flow"], rel_tol=1e-9)
    finally:
        INPUTS[12] = original
    deck = Presentation(ROOT / "docs/investor/AGROVERSE_INVESTOR_PITCH.pptx")
    assert len(deck.slides) == 15
    for slide in deck.slides:
        for shape in slide.shapes:
            assert shape.left >= 0 and shape.top >= 0
            assert shape.left + shape.width <= deck.slide_width + 100
            assert shape.top + shape.height <= deck.slide_height + 100
    images = sum(shape.shape_type == 13 for shape in deck.slides[3].shapes)
    assert images == 3
    print(f"Validated {formulas} formulas, 108 monthly projections and 15 slides with {images} screenshots.")


if __name__ == "__main__":
    main()
