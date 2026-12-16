"""Build the editable, hypothetical AGROVERSE growth model. Requires openpyxl."""

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.workbook.properties import CalcProperties

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "AGROVERSE_GROWTH_MODEL.xlsx"
FOREST = "254B35"
IVORY = "F7F6F1"
BLUE = "1756A9"

# All monetary inputs are INR. Values are hypotheses, not approved prices.
INPUTS = [
    ("INR per USD", 85, 85, 85, "Illustrative exchange rate, editable"),
    ("Pro Buyer monthly price", 6999, 6999, 6999, "Draft price per organization"),
    ("Pro Supplier monthly price", 4999, 4999, 4999, "Draft price per organization"),
    ("Enterprise monthly price", 35000, 35000, 35000, "Draft price per organization"),
    ("Buyer share of paid", .45, .45, .45, "Shares must total 100%"),
    ("Supplier share of paid", .50, .50, .50, "Shares must total 100%"),
    ("Enterprise share of paid", .05, .05, .05, "Shares must total 100%"),
    ("New paid organizations in month 1", 2, 3, 5, "Gross additions, not net growth"),
    ("Additional new paid per month", 1, 2, 4, "Linear increase in gross additions"),
    ("Monthly paid churn", .06, .04, .025, "Applied to prior month paid organizations"),
    ("Active free organizations in month 1", 20, 30, 50, "Assumes net active free organizations"),
    ("Net additional active free per month", 8, 15, 25, "Net of inactivity and conversion"),
    ("Research jobs per paid organization", 12, 12, 12, "Monthly average"),
    ("Research jobs per free organization", 2, 2, 2, "Monthly average"),
    ("AI compute cost per job", 8, 8, 8, "Estimated variable cost"),
    ("Search and data cost per job", 4, 4, 4, "Estimated variable cost; excludes paid data contracts"),
    ("Support cost per paid organization", 300, 300, 300, "Monthly direct service cost"),
    ("Support cost per free organization", 15, 15, 15, "Monthly direct service cost"),
    ("Hosting per month", 18000, 18000, 18000, "Fixed direct infrastructure"),
    ("Database per month", 8000, 8000, 8000, "Fixed direct infrastructure"),
    ("Marketing per month", 20000, 30000, 50000, "Acquisition spend, excludes sales salaries"),
    ("Other operating costs per month", 25000, 25000, 25000, "Fixed admin and product overhead estimate"),
]


def style_header(sheet, row=1):
    for cell in sheet[row]:
        cell.fill = PatternFill("solid", fgColor=FOREST)
        cell.font = Font(name="Calibri", bold=True, color="FFFFFF")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.row_dimensions[row].height = 32


def main():
    book = Workbook()
    book.calculation = CalcProperties(calcId=191029, fullCalcOnLoad=True)
    readme = book.active
    readme.title = "Read me"
    for line in [
        ["AGROVERSE AI | Planning model"],
        ["Hypothetical scenarios. No billing or approved prices."],
        ["Edit blue cells in Inputs. Open in Excel or LibreOffice to recalculate formulas."],
        ["All amounts are INR unless labeled USD. Exchange rate is a planning assumption."],
        ["Monthly sheets model recurring subscriptions only. New paid accounts earn a full month."],
        ["Churn applies to prior paid accounts. Fractional accounts represent expected values."],
        ["Direct costs include hosting, database, research and support. Marketing and overhead are operating costs."],
        ["Free active counts are net assumptions, not derived from paid conversion."],
        ["CAC uses marketing spend / new paid organizations and excludes sales labor."],
        ["LTV uses paid contribution / monthly churn, excluding fixed and free-tier costs."],
        ["Break-even is monthly operating profit >= 0; cumulative operating profit is shown separately."],
        ["Check that each paid-plan mix totals 100% on the Inputs sheet."],
        ["Taxes, financing, payment fees, enterprise onboarding and provider minimums are excluded."],
    ]:
        readme.append(line)
    readme.column_dimensions["A"].width = 110
    style_header(readme)
    inputs = book.create_sheet("Inputs")
    inputs.append(["Assumption", "Conservative", "Base", "Optimistic", "Definition"])
    for values in INPUTS:
        inputs.append(values)
    inputs.append([])
    inputs.append(["Paid plan mix check", "=SUM(B6:B8)", "=SUM(C6:C8)", "=SUM(D6:D8)", "Must equal 100%"])
    for cell in inputs[25][1:4]:
        cell.number_format = "0.0%"
    for row in inputs.iter_rows(min_row=2, min_col=2, max_col=4):
        for cell in row:
            cell.font = Font(color=BLUE)
    for row in (6, 7, 8, 11):
        for cell in inputs.iter_rows(min_row=row, max_row=row, min_col=2, max_col=4):
            for item in cell:
                item.number_format = "0.0%"
    inputs.freeze_panes = "B2"
    for col, width in {"A": 39, "B": 18, "C": 18, "D": 18, "E": 65}.items():
        inputs.column_dimensions[col].width = width
    style_header(inputs)
    summary = book.create_sheet("Scenario summary")
    summary.append(["Metric", "Conservative", "Base", "Optimistic"])
    metrics = ["12-month revenue INR", "12-month revenue USD", "12-month direct costs INR",
               "12-month gross margin", "12-month operating profit INR", "Month 12 paid organizations",
               "First profitable month", "Month 12 marketing CAC INR",
               "Paid contribution LTV INR", "Month 12 break-even paid organizations"]
    for metric in metrics:
        summary.append([metric])
    for index, scenario in enumerate(("Conservative", "Base", "Optimistic")):
        sheet = book.create_sheet(scenario)
        inp = get_column_letter(index + 2)
        sheet.append(["Monthly model · INR"] + [f"Month {n}" for n in range(1, 13)])
        labels = [
            "New paid organizations", "Closing paid organizations", "Active free organizations",
            "Blended monthly revenue per paid org", "Subscription revenue", "Research jobs",
            "AI and search costs", "Direct support costs", "Hosting and database",
            "Total direct costs", "Gross profit", "Gross margin", "Marketing",
            "Other operating costs", "Operating profit", "Profitable flag",
            "Cumulative operating profit", "Marketing CAC per new paid org",
            "Paid contribution per org", "Paid contribution LTV",
            "Break-even paid orgs at current free count",
        ]
        for label in labels:
            sheet.append([label])
        for month in range(1, 13):
            col = get_column_letter(month + 1)
            prev = get_column_letter(month)
            def ref(row, column=inp):
                return f"Inputs!${column}${row}"
            # Rows in Inputs start at 2. The closing balance retains fractional expectations.
            formulas = {
                2: f"={ref(9)}+({month}-1)*{ref(10)}",
                3: f"={col}2" if month == 1 else f"={prev}3*(1-{ref(11)})+{col}2",
                4: f"={ref(12)}+({month}-1)*{ref(13)}",
                5: f"=SUMPRODUCT(Inputs!${inp}$3:${inp}$5,Inputs!${inp}$6:${inp}$8)",
                6: f"={col}3*{col}5",
                7: f"={col}3*{ref(14)}+{col}4*{ref(15)}",
                8: f"={col}7*({ref(16)}+{ref(17)})",
                9: f"={col}3*{ref(18)}+{col}4*{ref(19)}",
                10: f"={ref(20)}+{ref(21)}",
                11: f"=SUM({col}8:{col}10)",
                12: f"={col}6-{col}11",
                13: f"=IFERROR({col}12/{col}6,0)",
                14: f"={ref(22)}",
                15: f"={ref(23)}",
                16: f"={col}12-{col}14-{col}15",
                17: f"=IF({col}16>=0,1,0)",
                18: f"={col}16" if month == 1 else f"={prev}18+{col}16",
                19: f"=IFERROR({col}14/{col}2,0)",
                20: f"={col}5-{ref(14)}*({ref(16)}+{ref(17)})-{ref(18)}",
                21: f'=IF({ref(11)}<=0,"N/A",{col}20/{ref(11)})',
                22: f'=IF({col}20<=0,"N/A",ROUNDUP(({col}10+{col}14+{col}15+{col}4*({ref(15)}*({ref(16)}+{ref(17)})+{ref(19)}))/{col}20,0))',
            }
            for row, formula in formulas.items():
                sheet.cell(row, month + 1, formula)
                sheet.cell(row, month + 1).number_format = "#,##0.0;[Red](#,##0.0)"
            sheet.cell(13, month + 1).number_format = "0.0%"
        sheet.freeze_panes = "B2"
        sheet.column_dimensions["A"].width = 40
        for n in range(2, 14):
            sheet.column_dimensions[get_column_letter(n)].width = 16
        style_header(sheet)
        outcol = get_column_letter(index + 2)
        fx = f"Inputs!{inp}2"
        formulas = [
            f"=SUM({scenario}!B6:M6)", f"={outcol}2/{fx}",
            f"=SUM({scenario}!B11:M11)", f"=IFERROR(({outcol}2-{outcol}4)/{outcol}2,0)",
            f"=SUM({scenario}!B16:M16)", f"={scenario}!M3",
            f'=IF(COUNTIF({scenario}!B17:M17,1)=0,"Not in 12 months",MATCH(1,{scenario}!B17:M17,0))',
            f"={scenario}!M19", f"={scenario}!M21", f"={scenario}!M22",
        ]
        for row, formula in enumerate(formulas, 2):
            summary[f"{outcol}{row}"] = formula
    summary.freeze_panes = "B2"
    summary.column_dimensions["A"].width = 43
    for col in ("B", "C", "D"):
        summary.column_dimensions[col].width = 22
        summary[f"{col}5"].number_format = "0.0%"
    style_header(summary)
    for sheet in book:
        sheet.sheet_view.showGridLines = False
    book.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    main()
