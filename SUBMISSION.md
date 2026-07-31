# Faym PM Internship Assignment

I used the supplied transaction PDF for the analysis below. It has 501 transactions, from January to July 2020. The code in `analysis.py` extracts the rows directly from the PDF and generates the chart and CSV outputs in `outputs/`.

## Part 1: Data questions

### Notes on the data

- I have treated `narration` as the payment category and `transaction_type` as the debit/credit flag.
- The file does not have a separate “load amount” column, so for the chart I used `transaction_amt`.
- For the cohort, a user enters a cohort in the first month in which they make a debit transaction. A user is counted once in each later month where they make at least one debit.

### 1. Seventh-highest IMPS debit

The answer is **9,525**.

I used `DENSE_RANK` so that “seventh-highest” means seventh-highest distinct amount, rather than the seventh row after sorting.

```sql
WITH imps_debits AS (
    SELECT
        transaction_amt,
        DENSE_RANK() OVER (ORDER BY transaction_amt DESC) AS amount_rank
    FROM transactions
    WHERE narration = 'IMPS'
      AND transaction_type = 'DEBIT'
)
SELECT transaction_amt AS seventh_highest_imps_debit
FROM imps_debits
WHERE amount_rank = 7;
```

### 2. Number of transactions by category

```sql
SELECT
    narration AS category,
    COUNT(*) AS transaction_count
FROM transactions
GROUP BY narration
ORDER BY transaction_count DESC, category;
```

| Category | Count |
|---|---:|
| IMPS | 272 |
| IFT | 89 |
| UPI | 86 |
| NEFT | 33 |
| RTGS | 21 |

I have included IFT because it is present in the data, even though it is not listed in the question examples.

### 3. Transaction amount distribution

The histogram with a normal-fit curve and the box plot are saved as `outputs/load_amount_bell_curve_and_box_plot.png`.

| Measure | Value |
|---|---:|
| Number of transactions | 501 |
| Total amount | 2,547,850 |
| Mean | 5,085.53 |
| Median | 5,206.00 |
| Standard deviation | 2,889.16 |
| Minimum | 108 |
| Q1 | 2,480 |
| Q3 | 7,571 |
| Maximum | 9,987 |
| IQR | 5,091 |

The average and median are quite close, so the distribution does not appear heavily skewed. The box plot also does not show obvious extreme outliers under the usual 1.5 × IQR rule.

### 4. Monthly cohort of active debit users

```sql
WITH debit_months AS (
    SELECT DISTINCT
        user_id,
        DATE_TRUNC('month', transaction_time)::date AS active_month
    FROM transactions
    WHERE transaction_type = 'DEBIT'
), user_cohorts AS (
    SELECT user_id, MIN(active_month) AS first_month
    FROM debit_months
    GROUP BY user_id
)
SELECT
    c.first_month,
    d.active_month,
    COUNT(DISTINCT d.user_id) AS active_users
FROM debit_months d
JOIN user_cohorts c ON c.user_id = d.user_id
GROUP BY c.first_month, d.active_month
ORDER BY c.first_month, d.active_month;
```

| First debit month / Active month | Jan | Feb | Mar | Apr | May | Jun | Jul |
|---|---:|---:|---:|---:|---:|---:|---:|
| Jan 2020 | 8 | 5 | 8 | 7 | 7 | 7 | 8 |
| Feb 2020 | 0 | 1 | 0 | 1 | 1 | 0 | 1 |
| Mar 2020 | 0 | 0 | 1 | 1 | 1 | 1 | 1 |

There are no new debit-user cohorts after March. I have left out all-zero rows for April–July to keep the view readable.

### 5. Users in the highest net-amount decile

Here, net amount is calculated exactly as requested: `DEBIT - CREDIT`. Since there are ten users, the highest decile contains one user.

```sql
WITH user_net_amount AS (
    SELECT
        user_id,
        SUM(CASE
            WHEN transaction_type = 'DEBIT' THEN transaction_amt
            ELSE -transaction_amt
        END) AS net_amount
    FROM transactions
    GROUP BY user_id
), ranked_users AS (
    SELECT
        user_id,
        net_amount,
        NTILE(10) OVER (ORDER BY net_amount DESC) AS net_decile
    FROM user_net_amount
)
SELECT user_id, net_amount
FROM ranked_users
WHERE net_decile = 1;
```

**Result: User 8, net amount = −35,804.** The value is negative because this user's credits are higher than their debits.

For context, the ranking starts as follows:

| Rank | User | Debit total | Credit total | Net amount |
|---:|---:|---:|---:|---:|
| 1 | 8 | 129,734 | 165,538 | −35,804 |
| 2 | 1 | 73,830 | 111,143 | −37,313 |
| 3 | 3 | 106,386 | 146,026 | −39,640 |
| 4 | 10 | 94,295 | 152,722 | −58,427 |
| 5 | 4 | 100,477 | 188,518 | −88,041 |

## Part 2: Returns automation agent

### What I would build

I would build a browser-based workflow that processes returns at a line-item level. The key point is that an order is only used to navigate to the right page; the actual unit of work is one SKU in that order. This avoids marking an entire order as returned when only one product was eligible.

The input sheet would contain one row per SKU. Along with the existing fields, I would add a unique `task_id`, return reason, preferred pickup/refund option, task status, return ID, refund amount, attempt count, timestamp, and error note.

### Flow

1. Pick the next `Pending` / `To Do` row and mark it `In progress` so another worker cannot process it at the same time.
2. Open the relevant platform and find the order.
3. Match the requested row with the product shown on the order using SKU/product name, variant, and quantity. If it is unclear, stop and send the row to review.
4. Check whether that specific item is still returnable.
5. Follow the available platform flow:
   - In a batch flow, select only the eligible items requested in the sheet, submit once, then record the result against every selected row.
   - In a sequential flow, complete the return steps separately for each line item.
6. After confirmation, capture the return ID, status, and refund amount. Write these back immediately before moving to the next SKU.
7. If an item is out of window or fails, record the reason and continue with the other line items. Do not abandon the rest of the order.

### How I would handle edge cases

| Situation | Agent behaviour |
|---|---|
| One SKU is out of the return window | Mark that SKU `Out of window` and `Needs human review`; continue with the others. |
| Confirmation page times out | Re-open the order and check whether a return ID already exists before retrying. It should never blindly submit again. |
| Product details do not match the sheet | Do not guess. Mark the line item for review with a screenshot/reference. |
| Platform UI changes | Fail safely for that platform, log the step that failed, and route the item to review. |
| Partial success in an order | Write a final result for each SKU; only treat the order as complete after every SKU is in a final state. |

### System design

```text
Excel / Google Sheet
        ↓
Task reader and row lock
        ↓
Return workflow
   ├── Amazon adapter
   ├── Flipkart adapter
   └── Audit log + write-back
```

The common workflow should not contain platform-specific selectors. Each platform adapter should implement small methods such as `find_order`, `match_item`, `check_eligibility`, `start_return`, and `read_confirmation`. That makes it easier to fix one platform when its UI changes without affecting the other.

Every action should be logged with the task ID, timestamp, platform, outcome, and a redacted evidence reference. This gives the operations team enough context to resolve exceptions and makes the workflow auditable.

### Safe rollout

I would begin with Flipkart test orders and one worker. The first version would run in dry-run mode: it would validate the order and SKU match but stop before the final confirmation. After validating the results, I would add a human approval step before submission. The useful metrics are line-item completion rate, time per return, retry rate, SKU mismatch rate, and percentage of tasks sent to manual review.

For authentication and challenges, a human should complete OTP, MFA, or CAPTCHA in the normal browser session. The automation should use approved access where available, respect platform limits and terms, and pause for human review instead of trying to bypass controls.

## Running the analysis

```bash
python3 -m pip install -r requirements.txt
python3 analysis.py
```
