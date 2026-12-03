import type { GuideSection } from './capmGuide'

export const MACRO_GUIDE: GuideSection[] = [
  {
    "heading": "What the scorecard answers",
    "paragraphs": [
      "Each week the Country Scorecard asks one question: which equity markets look strongest right now, and why? Each market gets five readings, one for its economy and four for its stock market. Each reading is green, yellow or red, and the five combine into one composite that points to overweight, neutral or underweight.",
      "Countries are judged against history, not against each other. Every country could be green at once, or none. A colour says good or bad versus normal; the order of the table says best or worst versus peers."
    ],
    "entries": []
  },
  {
    "heading": "The eleven markets",
    "paragraphs": [
      "Each market is measured through the ETF an investor would actually buy. Its holdings define the stocks used for breadth, and its consensus earnings are weighted exactly as the fund is."
    ],
    "entries": [
      {
        "term": "Developed (7)",
        "text": "U.S. (SPY), Canada (EWC), U.K. (EWU), Eurozone (EZU), Germany (EWG), France (EWQ), Japan (EWJ)."
      },
      {
        "term": "Emerging (4)",
        "text": "China (MCHI), Brazil (EWZ), South Korea (EWY), Taiwan (EWT)."
      }
    ]
  },
  {
    "heading": "The economy: eight indicators",
    "paragraphs": [
      "Four leading indicators, which tend to turn before the economy does, build the Macro Score. Four coincident indicators confirm what is happening now; they are shown on the Economic Scorecard but don't count towards the score."
    ],
    "entries": [
      {
        "term": "Manufacturing PMI · leading · 40%",
        "text": "Purchasing managers' orders, output and hiring. Above 50 means expanding. The earliest broad read on the cycle. Scored as a level."
      },
      {
        "term": "Services PMI · leading · 40%",
        "text": "The same survey for services, the bulk of most economies. Scored as a level."
      },
      {
        "term": "Consumer sentiment · leading · 10%",
        "text": "Household expectations, which feed into future spending. Uses the expectations component where available. Scored as a level."
      },
      {
        "term": "Housing permits or starts · leading · 10%",
        "text": "Rate-sensitive, so it turns early in the cycle. Year-on-year change, 3-month average."
      },
      {
        "term": "Real GDP · coincident",
        "text": "Total output: the broadest measure, but quarterly and late. Year-on-year change."
      },
      {
        "term": "Retail sales · coincident",
        "text": "Consumer spending, after inflation where needed. Year-on-year change, 3-month average."
      },
      {
        "term": "Industrial production · coincident",
        "text": "Factory, mining and utility output. Year-on-year change, 3-month average."
      },
      {
        "term": "Inflation (CPI) · coincident",
        "text": "Scored by distance from the 2% target (Brazil 3%): closer is better."
      }
    ]
  },
  {
    "heading": "From reading to colour",
    "paragraphs": [
      "Each reading is ranked against that country's own history since 2006, because 3% GDP growth is strong for Germany but weak for China. A reading in the top third of its history is green, the bottom third red, the middle third yellow.",
      "Example: a country's housing permits are up 6% on a year earlier (3-month average). Across its history since 2006, with crisis periods left out, that is higher than 78% of past readings: the 78th percentile, in the top third, so green. The same 6% could be an ordinary reading in a faster-growing economy and land in yellow there.",
      "Crises are left out because 2008-09 and 2020 are so extreme that, if included, a normal slowdown would look harmless. 2021 is also left out for growth rates, because they bounced mechanically off the 2020 collapse.",
      "Housing, retail sales and industrial production use 3-month averages, so a single odd month doesn't flip the colour.",
      "Stale data, over 4 months old for monthly series or 6 for quarterly ones, is still scored but flagged in the tooltip.",
      "The Macro Score is the weighted average of the four leading-indicator percentiles. Above two thirds is green, below one third red. If a country is missing an indicator, its weight is spread over the others. The PMIs dominate because they are monthly, timely, comparable across countries and well tested as leading indicators."
    ],
    "entries": []
  },
  {
    "heading": "The stock market: four signals",
    "paragraphs": [
      "Two signals are about prices and two about analysts' earnings estimates. Together they ask whether the market confirms or contradicts the economic picture.",
      "Example: an ETF that is up 5% over 3 months, 21% over 6 months and 24% over 12 months has Price Momentum of (5 + 21 + 24) ÷ 3 = +16.7%. Averaging three look-backs means no single window dominates.",
      "Momentum is one of the most persistent effects in markets: what has risen over 3 to 12 months tends to keep outperforming in the near term. It is measured in US dollars, so currency moves count.",
      "Price breadth separates healthy rallies from fragile ones. An index can rise on a handful of mega-caps while most stocks fall; breadth exposes that. It uses fixed bands rather than history because its price history is short.",
      "For momentum and the two earnings signals, green and red compare each market with the weekly history since 2006 of its own group: developed with developed, emerging with emerging. Emerging markets swing more, so mixing them would make developed markets look permanently neutral."
    ],
    "entries": [
      {
        "term": "Price Momentum",
        "text": "Is the market trending up? The average of the 3-, 6- and 12-month price change, in US dollars. Green or red: top or bottom third of history."
      },
      {
        "term": "Price Breadth",
        "text": "Is the move broad or narrow? The share of the ETF's stocks above their 200-day moving average. Green at 60% or more, red at 50% or less."
      },
      {
        "term": "Earnings Revisions Momentum",
        "text": "Are analysts raising forecasts? The average % change in consensus forward EPS over 4 and 13 weeks. Green or red: top or bottom third of history."
      },
      {
        "term": "Earnings Breadth",
        "text": "How many companies are being raised versus cut? Companies raised minus companies cut, divided by all companies, over the last month. Green or red: top or bottom third of history."
      }
    ]
  },
  {
    "heading": "What forward earnings means",
    "paragraphs": [
      "Analysts forecast calendar years: this year and next. The scorecard blends the two by how much of each year still lies ahead, so the number always represents roughly the next twelve months. That avoids a fake jump when the forecast year rolls over.",
      "In the fourth quarter, earnings revisions are almost entirely about next year. A market can see this year's numbers cut and still score well if next year's are being raised."
    ],
    "entries": [
      {
        "term": "1 January to mid-March",
        "text": "100% this year's forecast."
      },
      {
        "term": "Mid-March, after the roll",
        "text": "About 80% this year, 20% next year."
      },
      {
        "term": "End of June",
        "text": "About 50% each."
      },
      {
        "term": "End of September",
        "text": "About 25% this year, 75% next year."
      },
      {
        "term": "Late November",
        "text": "About 10% this year, 90% next year."
      }
    ]
  },
  {
    "heading": "Revisions Momentum versus Earnings Breadth",
    "paragraphs": [
      "Revisions Momentum measures the size of the change in the market's consensus EPS, weighted so large companies dominate. Earnings Breadth measures how widespread it is, counting each company once regardless of size. When both agree the signal is strongest; a rising average with negative breadth usually means one or two giants are carrying the index.",
      "Example: an ETF holds 200 companies. Over the last month 90 had their consensus estimate raised, 60 were unchanged and 50 were cut. Earnings Breadth = (90 − 50) ÷ 200 = +20%."
    ],
    "entries": []
  },
  {
    "heading": "Putting it together",
    "paragraphs": [
      "Each of the five columns scores +1 for green, 0 for yellow and −1 for red. The composite is their weighted average: the Macro Score 40%, each market signal 15%. A composite of +0.4 or more is green, −0.4 or less is red. If a market is missing a column, its weight is spread over the others.",
      "Worked example for a hypothetical country: the contributions add up to a composite of +0.55, which is green. With the Macro Score yellow instead, the same market signals give +0.15: yellow. A strong composite needs the economy and the market to agree."
    ],
    "entries": [
      {
        "term": "Macro Score, green",
        "text": "+1 × 40% = +0.40."
      },
      {
        "term": "Price Momentum, yellow",
        "text": "0 × 15% = 0.00."
      },
      {
        "term": "Price Breadth, green",
        "text": "+1 × 15% = +0.15."
      },
      {
        "term": "Earnings Revisions Momentum, green",
        "text": "+1 × 15% = +0.15."
      },
      {
        "term": "Earnings Breadth, red",
        "text": "−1 × 15% = −0.15."
      }
    ]
  },
  {
    "heading": "The macro-versus-market chart",
    "paragraphs": [
      "Below the Equity Scorecard, each country is plotted with its Macro Score across and its Market Score up. The Market Score is the average percentile of the four market signals. The 1M and 3M buttons draw a tail back to where it was. Direction of travel often matters more than position: a country moving up and to the right is heading towards confirmation, while one sliding down out of the top right has a strong economy but a fading market."
    ],
    "entries": [
      {
        "term": "Top right",
        "text": "Strong economy, strong market. Confirmation: the strongest case for an overweight."
      },
      {
        "term": "Bottom right",
        "text": "Strong economy, weak market. The market isn't buying it: an opportunity, or a risk the data don't show yet. Investigate."
      },
      {
        "term": "Top left",
        "text": "Weak economy, strong market. Looking past weak data, often early in a recovery, or running ahead of fundamentals."
      },
      {
        "term": "Bottom left",
        "text": "Weak economy, weak market. The case for an underweight."
      }
    ]
  },
  {
    "heading": "Where the data comes from",
    "paragraphs": [
      "Three files are uploaded in the Data dialog each week: the FactSet pull (weekly consensus estimates and current holdings for each ETF), the Bloomberg macro series and the S&P Global PMIs. Each file's How to get it steps explain the terminal refresh.",
      "Daily closing prices for the roughly 1,800 stocks the ETFs hold download automatically from Yahoo after each FactSet upload; the spinner in the header shows the progress. The page rebuilds by itself when new data arrives.",
      "Uploads are checked before they are used. A Bloomberg file that still contains live formulas, a workbook with a missing tab and a FactSet pull saved before its refresh finished are all refused with a message saying what to fix.",
      "The scorecard is only as fresh as the last upload, and economic data arrive with a lag: GDP, for example, is quarterly and published weeks after the quarter ends. The economy columns describe the latest published reading, not today; each tooltip shows its date."
    ],
    "entries": []
  },
  {
    "heading": "Using it",
    "paragraphs": [
      "Questions worth asking: is a signal new this week, or has it been in place for months? Which column would have to change for the composite to flip? Check the value in the tooltip, not just the colour, because a reading near a threshold can flip back next week. Is the move broad or concentrated in a few large companies? Does the macro story match the market story, and if not, which do you believe?"
    ],
    "entries": [
      {
        "term": "1. Composite first",
        "text": "What is green or red, and what changed colour since last week?"
      },
      {
        "term": "2. Find the driver",
        "text": "Economy, market, or both? Green on everything beats green on the Macro Score alone."
      },
      {
        "term": "3. Look for agreement",
        "text": "Rising prices with falling estimates, or the reverse, is a divergence that needs an explanation."
      },
      {
        "term": "4. Check direction",
        "text": "Use the 1M and 3M tails and the charts. Red improving to yellow can matter more than a stable green."
      },
      {
        "term": "5. Check valuation",
        "text": "The same scorecard at a record forward P/E carries more risk than at an average one."
      },
      {
        "term": "6. Add judgement",
        "text": "Policy, currency, elections, earnings season, commodities. The scorecard tells you where to look; research tells you whether to act."
      }
    ]
  },
  {
    "heading": "Limits",
    "paragraphs": [],
    "entries": [
      {
        "term": "Signals, not forecasts",
        "text": "Green means conditions have historically been supportive, not that returns will be positive."
      },
      {
        "term": "History is the yardstick",
        "text": "Structural change, such as a new inflation regime or a shift in a market's sector mix, can move what normal means."
      },
      {
        "term": "Estimates lag",
        "text": "Analysts revise gradually. That is why revisions persist, and also why they can miss sharp shocks."
      },
      {
        "term": "Economic data are late and revised",
        "text": "The score leans on surveys for that reason."
      },
      {
        "term": "Survivorship",
        "text": "Price breadth uses today's ETF holdings for past dates too, which flatters recent history slightly."
      },
      {
        "term": "Currency",
        "text": "Momentum is in US dollars, so a strong local market with a falling currency can still score weakly."
      }
    ]
  },
  {
    "heading": "Glossary",
    "paragraphs": [],
    "entries": [
      {
        "term": "PMI",
        "text": "A monthly purchasing managers' survey from S&P Global; 50 separates expansion from contraction."
      },
      {
        "term": "Percentile",
        "text": "Where a reading sits in a history: the 80th is higher than 80% of past readings."
      },
      {
        "term": "Consensus estimate",
        "text": "The average analyst earnings forecast."
      },
      {
        "term": "CY1 and CY2",
        "text": "This and next calendar year's earnings forecasts."
      },
      {
        "term": "Forward EPS",
        "text": "The blend of CY1 and CY2 covering roughly the next 12 months."
      },
      {
        "term": "200-day moving average",
        "text": "The average close over about 10 months; trading above it means an uptrend."
      },
      {
        "term": "Breadth",
        "text": "How many constituents take part in a move, as opposed to its size."
      },
      {
        "term": "Composite",
        "text": "The weighted average of the five column scores of +1, 0 or −1."
      }
    ]
  }
]
