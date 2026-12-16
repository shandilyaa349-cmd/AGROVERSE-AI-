# Financial assumptions and review

All model numbers are hypothetical estimates in INR. No actual revenue, customer count, cash balance, valuation or funding commitment has been supplied.

## Model mechanics

- New organizations start at 25 / 50 / 80 per month in the conservative / base / optimistic cases. Monthly additions increase by 2 / 5 / 8. Immediate paid conversion is 4% / 6% / 8%.
- Monthly paid churn is 6% / 4% / 2.5%. Free attrition is 3%. Churn applies to the prior balance. Fractional counts represent expected values.
- The paid mix is 45% Pro Buyer, 50% Pro Supplier and 5% Enterprise. Proposed prices are INR 6,999 / 4,999 / 35,000 monthly. The weighted subscription price is INR 7,399.05. New paid accounts contribute a full month of revenue.
- AI usage revenue is zero by default. The optional scenario switch assumes two extra jobs per paid organization at INR 100 each. This switch changes the spreadsheet only.
- Research costs assume INR 8 compute and INR 4 search per job, 12 included jobs per paid organization and 2 per active free organization. Extra usage adds costs when enabled.
- Direct support costs INR 300 per paid and INR 15 per free organization per month. Hosting and database start at INR 18,000 and INR 8,000 monthly and grow 25% annually.
- Salaries start at INR 450,000 monthly and grow 25% annually. Other operating costs start at INR 90,000 and grow 10% annually. Marketing costs INR 800 / 600 / 450 per new organization. Capital expenditure is INR 10,000 monthly.
- Opening cash of INR 1 crore is an illustration. Cash flow assumes same-month collection and payment, with no taxes, financing, working capital or payment fees. Replace these assumptions with actual budgets and collection terms.
- Marketing CAC is marketing spend divided by new paid organizations. It excludes sales payroll. Gross margin deducts research, infrastructure and direct support. Peak funding need is the maximum cumulative net outflow plus a 20% reserve, before existing cash or new financing.

## Scenario results

| Estimate | Conservative | Base | Optimistic |
| --- | ---: | ---: | ---: |
| Year 1 revenue | INR 6.14 lakh | INR 20.77 lakh | INR 46.49 lakh |
| Year 2 revenue | INR 18.57 lakh | INR 70.71 lakh | INR 167.12 lakh |
| Year 3 revenue | INR 31.94 lakh | INR 132.26 lakh | INR 327.60 lakh |
| Month 36 paid organizations | 43 | 183 | 462 |
| First nonnegative monthly cash flow | Beyond 36 months | Month 32 | Month 12 |
| First negative cash balance with illustrative opening cash | Month 17 | Month 30 | Beyond 36 months |
| Peak funding need including reserve | INR 276.30 lakh | INR 120.64 lakh | INR 42.34 lakh |

These outputs are not a recommended raise. In the base case cash becomes negative before monthly cash flow turns positive, even though the modeled closing month 36 balance recovers. The plan requires additional liquidity or lower spend before that point. Founder-approved funding and valuation remain TBD.

The [earlier 12-month growth model](../AGROVERSE_GROWTH_MODEL.xlsx) uses a simpler cost base. This model adds salary growth, capital expenditure and a signup funnel, so the outputs differ. Neither model represents actual results.
