"""Create the editable, hypothetical 36-month investor model."""

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.workbook.properties import CalcProperties

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "investor" / "AGROVERSE_36M_MODEL.xlsx"
SCENARIOS = ("Conservative", "Base", "Optimistic")
INPUTS = [
    ("Illustrative opening cash INR", 10000000, 10000000, 10000000),
    ("New organizations in month 1", 25, 50, 80),
    ("Additional new organizations per month", 2, 5, 8),
    ("Immediate paid conversion", .04, .06, .08),
    ("Monthly paid churn", .06, .04, .025),
    ("Monthly free attrition", .03, .03, .03),
    ("Pro Buyer share of paid", .45, .45, .45),
    ("Pro Supplier share of paid", .50, .50, .50),
    ("Enterprise share of paid", .05, .05, .05),
    ("Pro Buyer monthly price INR", 6999, 6999, 6999),
    ("Pro Supplier monthly price INR", 4999, 4999, 4999),
    ("Enterprise monthly price INR", 35000, 35000, 35000),
    ("AI usage monetization enabled 0 or 1", 0, 0, 0),
    ("Extra jobs per paid organization", 2, 2, 2),
    ("Price per extra job INR", 100, 100, 100),
    ("Included jobs per paid organization", 12, 12, 12),
    ("Jobs per active free organization", 2, 2, 2),
    ("AI compute cost per job INR", 8, 8, 8),
    ("Search and data cost per job INR", 4, 4, 4),
    ("Support per paid organization INR", 300, 300, 300),
    ("Support per free organization INR", 15, 15, 15),
    ("Monthly hosting INR", 18000, 18000, 18000),
    ("Monthly database INR", 8000, 8000, 8000),
    ("Annual infrastructure growth", .25, .25, .25),
    ("Monthly salaries INR", 450000, 450000, 450000),
    ("Annual salary growth", .25, .25, .25),
    ("Monthly other operating costs INR", 90000, 90000, 90000),
    ("Annual other cost growth", .10, .10, .10),
    ("Marketing cost per new organization INR", 800, 600, 450),
    ("Monthly capital expenditure INR", 10000, 10000, 10000),
    ("Funding reserve buffer", .20, .20, .20),
    ("Opening active free organizations", 0, 0, 0),
    ("Opening paid organizations", 0, 0, 0),
]
LABELS = [
    "New organizations", "New paid organizations", "Closing active free organizations",
    "Closing paid organizations", "Paid organizations churned", "Blended subscription price",
    "Subscription revenue", "Optional AI usage revenue", "Total revenue", "Research jobs",
    "AI compute expense", "Search and data expense", "Hosting and database", "Direct support",
    "Total direct costs", "Gross profit", "Gross margin", "Salaries", "Marketing",
    "Other operating costs", "Capital expenditure", "Net cash flow", "Opening cash",
    "Closing cash", "Cumulative net cash flow", "Marketing CAC per new paid org",
    "Paid churn rate", "Nonnegative cash flow flag", "Negative cash balance flag",
]


def simulate(index):
    """Independent numeric calculation for checking the formula workbook and deck."""
    v = [None] + [row[index + 1] for row in INPUTS]
    free, paid, cash, cumulative = v[32], v[33], v[1], 0
    arpa = sum(v[i] * v[i + 3] for i in range(7, 10))
    results = []
    for month in range(36):
        year = month // 12
        new = v[2] + month * v[3]
        new_paid = new * v[4]
        free = free * (1 - v[6]) + new - new_paid
        paid = paid * (1 - v[5]) + new_paid
        revenue = paid * (arpa + v[13] * v[14] * v[15])
        jobs = paid * (v[16] + v[13] * v[14]) + free * v[17]
        direct = jobs * (v[18] + v[19]) + (v[22] + v[23]) * (1 + v[24]) ** year
        direct += paid * v[20] + free * v[21]
        cash_flow = revenue - direct - v[25] * (1 + v[26]) ** year
        cash_flow -= new * v[29] + v[27] * (1 + v[28]) ** year + v[30]
        cash += cash_flow
        cumulative += cash_flow
        results.append({"revenue": revenue, "direct": direct, "cash_flow": cash_flow, "cash": cash,
                        "cumulative": cumulative, "free": free, "paid": paid})
    return results


def header(sheet):
    for cell in sheet[1]:
        cell.fill = PatternFill("solid", fgColor="254B35")
        cell.font = Font(bold=True, color="FFFFFF")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    sheet.row_dimensions[1].height = 30
    sheet.sheet_view.showGridLines = False


def main():
    wb = Workbook()
    wb.calculation = CalcProperties(calcId=191029, fullCalcOnLoad=True)
    guide = wb.active
    guide.title = "Read me"
    for line in [
        "AGROVERSE AI | Investor planning model",
        "All figures are hypothetical INR estimates. Actuals, funding ask and valuation are TBD.",
        "Edit blue cells on Inputs. Open in Excel or LibreOffice to calculate formulas.",
        "New organizations convert immediately at the assumed rate. Free attrition and paid churn apply to prior balances.",
        "Fractional organizations are expected values. New paid organizations earn a full month of revenue.",
        "AI usage revenue is disabled by default. Enabling the assumption does not enable billing in the product.",
        "Research costs include included jobs and any enabled extra jobs. No paid provider contract minimum is included.",
        "Net cash flow assumes revenue and costs are settled in the same month and deducts capital expenditure.",
        "Taxes, financing, working capital and payment fees are excluded. Add them before a funding decision.",
        "Funding need is peak cumulative net outflow plus the reserve buffer. Opening cash is illustrative, not actual.",
        "Marketing CAC excludes sales salaries. Runway is the first month with a negative closing cash balance.",
        "Mix shares must sum to 100%. Verify assumptions against actual cohort and cost data.",
    ]:
        guide.append([line])
    guide.column_dimensions["A"].width = 115
    header(guide)
    inputs = wb.create_sheet("Inputs")
    inputs.append(["Assumption", *SCENARIOS])
    for row in INPUTS:
        inputs.append(row)
    inputs.append(["Plan mix check", "=SUM(B8:B10)", "=SUM(C8:C10)", "=SUM(D8:D10)"])
    for row in inputs.iter_rows(min_row=2, max_row=34, min_col=2, max_col=4):
        for cell in row:
            cell.font = Font(color="1756A9")
            if cell.row in (5, 6, 7, 8, 9, 10, 25, 27, 29, 32):
                cell.number_format = "0.0%"
    for cell in inputs[35][1:4]:
        cell.number_format = "0.0%"
    inputs.column_dimensions["A"].width = 46
    for col in "BCD":
        inputs.column_dimensions[col].width = 20
    inputs.freeze_panes = "B2"
    header(inputs)
    summary = wb.create_sheet("Annual summary")
    summary.append(["Metric", *[f"{s} Y{y}" for s in SCENARIOS for y in (1, 2, 3)]])
    annual_labels = [
        "New organizations", "Closing free organizations", "Closing paid organizations",
        "Subscription revenue INR", "AI usage revenue INR", "Total revenue INR",
        "Direct costs INR", "Gross margin", "Salaries INR", "Marketing INR",
        "Other operating costs INR", "Capital expenditure INR", "Net cash flow INR",
        "Closing cash INR", "New paid organizations", "Marketing CAC INR",
    ]
    for label in annual_labels:
        summary.append([label])
    overview = wb.create_sheet("Funding overview")
    overview.append(["Scenario", "First cash-flow break-even month", "First negative cash month",
                     "Peak cumulative funding need plus reserve INR", "Month 36 paid", "Month 36 free"])
    for idx, name in enumerate(SCENARIOS):
        sheet = wb.create_sheet(name)
        sheet.append(["Monthly projections INR"] + [f"M{m}" for m in range(1, 37)])
        for label in LABELS:
            sheet.append([label])
        ic = get_column_letter(idx + 2)

        def inp(row, col=ic):
            return f"Inputs!${col}${row + 1}"

        for month in range(1, 37):
            c = get_column_letter(month + 1)
            p = get_column_letter(month)
            year = (month - 1) // 12
            formulas = {
                2: f"{inp(2)}+({month}-1)*{inp(3)}",
                3: f"{c}2*{inp(4)}",
                4: f"{inp(32)}*(1-{inp(6)})+{c}2-{c}3" if month == 1 else f"{p}4*(1-{inp(6)})+{c}2-{c}3",
                5: f"{inp(33)}*(1-{inp(5)})+{c}3" if month == 1 else f"{p}5*(1-{inp(5)})+{c}3",
                6: f"{inp(33)}*{inp(5)}" if month == 1 else f"{p}5*{inp(5)}",
                7: f"SUMPRODUCT(Inputs!${ic}$8:${ic}$10,Inputs!${ic}$11:${ic}$13)",
                8: f"{c}5*{c}7", 9: f"{c}5*{inp(13)}*{inp(14)}*{inp(15)}",
                10: f"SUM({c}8:{c}9)",
                11: f"{c}5*({inp(16)}+{inp(13)}*{inp(14)})+{c}4*{inp(17)}",
                12: f"{c}11*{inp(18)}", 13: f"{c}11*{inp(19)}",
                14: f"({inp(22)}+{inp(23)})*(1+{inp(24)})^{year}",
                15: f"{c}5*{inp(20)}+{c}4*{inp(21)}",
                16: f"SUM({c}12:{c}15)", 17: f"{c}10-{c}16",
                18: f"IFERROR({c}17/{c}10,0)",
                19: f"{inp(25)}*(1+{inp(26)})^{year}", 20: f"{c}2*{inp(29)}",
                21: f"{inp(27)}*(1+{inp(28)})^{year}", 22: inp(30),
                23: f"{c}17-SUM({c}19:{c}22)",
                24: inp(1) if month == 1 else f"{p}25",
                25: f"{c}24+{c}23",
                26: f"{c}23" if month == 1 else f"{p}26+{c}23",
                27: f"IFERROR({c}20/{c}3,0)", 28: inp(5),
                29: f"IF({c}23>=0,1,0)", 30: f"IF({c}25<0,1,0)",
            }
            for row, formula in formulas.items():
                sheet.cell(row, month + 1, "=" + formula).number_format = "#,##0.0;[Red](#,##0.0)"
            for row in (18, 28):
                sheet.cell(row, month + 1).number_format = "0.0%"
        sheet.column_dimensions["A"].width = 36
        for col in range(2, 38):
            sheet.column_dimensions[get_column_letter(col)].width = 16
        sheet.freeze_panes = "B2"
        header(sheet)
        for year in range(3):
            start, end = get_column_letter(2 + year * 12), get_column_letter(13 + year * 12)
            outcol = get_column_letter(2 + idx * 3 + year)
            def span(row, s=name, a=start, b=end):
                return f"{s}!{a}{row}:{b}{row}"
            def close(row, s=name, b=end):
                return f"{s}!{b}{row}"
            formulas = [
                f"SUM({span(2)})", close(4), close(5), f"SUM({span(8)})", f"SUM({span(9)})",
                f"SUM({span(10)})", f"SUM({span(16)})",
                f"IFERROR(({outcol}7-{outcol}8)/{outcol}7,0)",
                f"SUM({span(19)})", f"SUM({span(20)})", f"SUM({span(21)})",
                f"SUM({span(22)})", f"SUM({span(23)})", close(25), f"SUM({span(3)})",
                f"IFERROR({outcol}11/{outcol}16,0)",
            ]
            for row, formula in enumerate(formulas, 2):
                summary[f"{outcol}{row}"] = "=" + formula
                summary[f"{outcol}{row}"].number_format = "0.0%" if row == 9 else "#,##0.0;[Red](#,##0.0)"
        overview.append([
            name, f'=IF(COUNTIF({name}!B29:AK29,1)=0,"Beyond 36 months",MATCH(1,{name}!B29:AK29,0))',
            f'=IF(COUNTIF({name}!B30:AK30,1)=0,"Beyond 36 months",MATCH(1,{name}!B30:AK30,0))',
            f"=MAX(0,-MIN({name}!B26:AK26))*(1+{inp(31)})",
            f"={name}!AK5", f"={name}!AK4",
        ])
    summary.column_dimensions["A"].width = 35
    for col in range(2, 11):
        summary.column_dimensions[get_column_letter(col)].width = 20
    summary.freeze_panes = "B2"
    header(summary)
    for col in range(1, 7):
        overview.column_dimensions[get_column_letter(col)].width = 28 if col != 4 else 44
    header(overview)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    print(OUT)
    for i, name in enumerate(SCENARIOS):
        data = simulate(i)
        years = [round(sum(m["revenue"] for m in data[y*12:(y+1)*12])) for y in range(3)]
        print(name, "annual revenue", years, "month 36 paid", round(data[-1]["paid"], 1),
              "ending cash", round(data[-1]["cash"]))


if __name__ == "__main__":
    main()
