# Investor preparation package

Internal drafts for founder review. Nothing has been published or sent.

- [15-slide pitch deck](AGROVERSE_INVESTOR_PITCH.pptx)
- [Business plan](BUSINESS_PLAN.md)
- [Market sizing and competitor research](MARKET_AND_COMPETITORS.md)
- [Editable 36-month financial model](AGROVERSE_36M_MODEL.xlsx)
- [Financial assumptions](FINANCIAL_ASSUMPTIONS.md)
- [Fundraising plan](FUNDRAISING_PLAN.md)
- [Five-minute demo](DEMO_SCRIPT.md)
- [Investor one-pager](ONE_PAGER.md)
- [Data room and communications](DATA_ROOM_AND_COMMUNICATIONS.md)

The deck embeds local synthetic screenshots. Open the spreadsheet in Excel or LibreOffice to recalculate formulas. Edit blue cells on Inputs. No billing or external integration is enabled by editing the workbook.

## Rebuild and verify

The scripts require Python with openpyxl, python-pptx and Pillow. Run from the repository root.

```text
python scripts/build_investor_financials.py
python scripts/build_investor_deck.py
python scripts/verify_investor_package.py
```

The verifier evaluates the formula subset used in this workbook, compares all 108 scenario-month projections with a separate numeric simulation and tests optional AI usage revenue. It also checks the slide count, shape bounds and screenshot count. This is local validation. Final visual review in PowerPoint and recalculation in a spreadsheet application remain recommended.

## Founder review

Confirm the legal entity, team biographies, contact details, actual financial statements, customer validation and permission to disclose evidence. Decide funding amount, instrument, valuation, hiring plan and approved use of funds. Validate all assumptions and obtain legal review before sharing.
