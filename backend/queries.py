"""Every SQL statement the GymBase app runs, in one place.

Searches S1-S5 and reports C1-C5 are what the UI shows under "Show SQL".
Named placeholders like %(as_of)s are filled in by mysql-connector, never by
string formatting, so user input can't change the query.
"""

# ---------------------------------------------------------------------------
# Lookups for dropdowns
# ---------------------------------------------------------------------------
PLANS = "SELECT P_ID, Name, Monthly_Fee FROM Plan ORDER BY P_ID"
STYLES = "SELECT S_ID, Name, Description FROM Style ORDER BY Name"
TRAINERS = "SELECT T_ID, Fname, Lname FROM Trainer ORDER BY Lname, Fname"
MEMBERS_LIST = "SELECT M_ID, Fname, Lname FROM Member ORDER BY Lname, Fname"
MEMBERSHIPS_LIST = """
SELECT ms.MS_ID, ms.M_ID, m.Fname, m.Lname, pl.Name AS Plan, ms.Locked_Fee,
       ms.Start_Date, ms.End_Date
FROM Membership ms
JOIN Member m ON m.M_ID = ms.M_ID
JOIN Plan pl ON pl.P_ID = ms.P_ID
ORDER BY m.Lname, m.Fname, ms.Start_Date"""

# ---------------------------------------------------------------------------
# Simple searches
# ---------------------------------------------------------------------------
S1_MEMBER_SEARCH = """
-- S1: Find members by name, email or phone, with their current plan
SELECT m.M_ID, m.Fname, m.Lname, m.Phone, m.Email,
       pl.Name AS Current_Plan, ms.Start_Date AS Member_Since
FROM Member m
LEFT JOIN Membership ms
       ON ms.M_ID = m.M_ID
      AND ms.Start_Date <= CURDATE()
      AND (ms.End_Date IS NULL OR ms.End_Date >= CURDATE())
LEFT JOIN Plan pl ON pl.P_ID = ms.P_ID
WHERE %(q)s IS NULL
   OR CONCAT(m.Fname, ' ', m.Lname) LIKE %(q_like)s
   OR m.Email LIKE %(q_like)s
   OR m.Phone LIKE %(q_like)s
ORDER BY m.Lname, m.Fname"""

S2_SESSION_SEARCH = """
-- S2: Sessions by style and date range, with trainers and spots left
SELECT s.SESH_ID, st.Name AS Style, s.Date, s.Start_Time, s.Length, s.Capacity,
       (SELECT COUNT(*) FROM Books b WHERE b.SESH_ID = s.SESH_ID) AS Booked,
       s.Capacity - (SELECT COUNT(*) FROM Books b WHERE b.SESH_ID = s.SESH_ID) AS Spots_Left,
       (SELECT GROUP_CONCAT(CONCAT(t.Fname, ' ', t.Lname) ORDER BY t.Lname SEPARATOR ', ')
          FROM Taught_By tb JOIN Trainer t ON t.T_ID = tb.T_ID
         WHERE tb.SESH_ID = s.SESH_ID) AS Trainers
FROM Session s
JOIN Style st ON st.S_ID = s.S_ID
WHERE (%(style)s IS NULL OR s.S_ID = %(style)s)
  AND (%(date_from)s IS NULL OR s.Date >= %(date_from)s)
  AND (%(date_to)s IS NULL OR s.Date <= %(date_to)s)
ORDER BY s.Date DESC, s.Start_Time"""

S3_PAYMENT_SEARCH = """
-- S3: Payment history by member and/or date range
SELECT p.PAY_ID, p.Date, p.Amount, p.MS_ID,
       m.M_ID, m.Fname, m.Lname, pl.Name AS Plan
FROM Payment p
JOIN Membership ms ON ms.MS_ID = p.MS_ID
JOIN Member m ON m.M_ID = ms.M_ID
JOIN Plan pl ON pl.P_ID = ms.P_ID
WHERE (%(member)s IS NULL OR m.M_ID = %(member)s)
  AND (%(date_from)s IS NULL OR p.Date >= %(date_from)s)
  AND (%(date_to)s IS NULL OR p.Date <= %(date_to)s)
ORDER BY p.Date DESC, p.PAY_ID DESC"""

S4_SESSION_ROSTER = """
-- S4: Roster for one session: who booked it and when
SELECT m.M_ID, m.Fname, m.Lname, m.Phone, b.Booking_Date
FROM Books b
JOIN Member m ON m.M_ID = b.M_ID
WHERE b.SESH_ID = %(sesh_id)s
ORDER BY m.Lname, m.Fname"""

S5_MEMBERSHIP_SEARCH = """
-- S5: Memberships by plan and status (active / ended / upcoming as of today)
SELECT * FROM (
    SELECT ms.MS_ID, m.M_ID, m.Fname, m.Lname, ms.P_ID, pl.Name AS Plan,
           pl.Monthly_Fee AS List_Fee, ms.Locked_Fee, ms.Start_Date, ms.End_Date,
           CASE WHEN ms.Start_Date > CURDATE() THEN 'Upcoming'
                WHEN ms.End_Date IS NOT NULL AND ms.End_Date < CURDATE() THEN 'Ended'
                ELSE 'Active' END AS Status
    FROM Membership ms
    JOIN Member m ON m.M_ID = ms.M_ID
    JOIN Plan pl ON pl.P_ID = ms.P_ID
    WHERE (%(plan)s IS NULL OR ms.P_ID = %(plan)s)
) x
WHERE (%(status)s IS NULL OR Status = %(status)s)
ORDER BY Lname, Fname, Start_Date"""

# ---------------------------------------------------------------------------
# Complex reports (together they use all 9 tables)
# ---------------------------------------------------------------------------
C1_BALANCES = """
-- C1: Account balances as of a date
-- Tables: Member, Membership, Plan, Payment
-- A membership is billed its Locked_Fee once per month starting on Start_Date,
-- up to End_Date (if any) or the as-of date. Balance = billed - paid.
SELECT m.M_ID, CONCAT(m.Fname, ' ', m.Lname) AS Member,
       ms.MS_ID, pl.Name AS Plan, pl.Monthly_Fee AS List_Fee, ms.Locked_Fee,
       ms.Start_Date, ms.End_Date,
       bill.Cycles,
       bill.Cycles * ms.Locked_Fee AS Billed,
       COALESCE(paid.Total, 0) AS Paid,
       bill.Cycles * ms.Locked_Fee - COALESCE(paid.Total, 0) AS Balance,
       CASE WHEN bill.Cycles * ms.Locked_Fee - COALESCE(paid.Total, 0) > 0 THEN 'Owes'
            WHEN bill.Cycles * ms.Locked_Fee - COALESCE(paid.Total, 0) < 0 THEN 'Credit'
            ELSE 'Paid up' END AS Status
FROM Membership ms
JOIN Member m ON m.M_ID = ms.M_ID
JOIN Plan pl ON pl.P_ID = ms.P_ID
JOIN (
    SELECT MS_ID,
           CASE WHEN Start_Date > %(as_of)s THEN 0
                ELSE TIMESTAMPDIFF(MONTH, Start_Date,
                                   LEAST(COALESCE(End_Date, %(as_of)s), %(as_of)s)) + 1
           END AS Cycles
    FROM Membership
) bill ON bill.MS_ID = ms.MS_ID
LEFT JOIN (
    SELECT MS_ID, SUM(Amount) AS Total
    FROM Payment
    WHERE Date <= %(as_of)s
    GROUP BY MS_ID
) paid ON paid.MS_ID = ms.MS_ID
WHERE %(only_owing)s = 0
   OR bill.Cycles * ms.Locked_Fee - COALESCE(paid.Total, 0) <> 0
ORDER BY Balance DESC, m.Lname, m.Fname"""

C2_TRAINER_UTILIZATION = """
-- C2: Trainer workload and how full their classes are
-- Tables: Trainer, Taught_By, Session, Style, Books
SELECT t.T_ID, CONCAT(t.Fname, ' ', t.Lname) AS Trainer,
       COUNT(s.SESH_ID) AS Sessions,
       COALESCE(SUM(s.Length), 0) AS Minutes_Taught,
       GROUP_CONCAT(DISTINCT st.Name ORDER BY st.Name SEPARATOR ', ') AS Styles,
       COALESCE(SUM(sb.Booked), 0) AS Bookings,
       COALESCE(SUM(s.Capacity), 0) AS Seats,
       ROUND(100 * SUM(sb.Booked) / NULLIF(SUM(s.Capacity), 0), 1) AS Fill_Pct,
       SUM(CASE WHEN sb.Booked = s.Capacity THEN 1 ELSE 0 END) AS Full_Sessions,
       SUM(CASE WHEN co.Trainer_Count > 1 THEN 1 ELSE 0 END) AS Co_Taught
FROM Trainer t
LEFT JOIN Taught_By tb ON tb.T_ID = t.T_ID
LEFT JOIN Session s ON s.SESH_ID = tb.SESH_ID
     AND (%(date_from)s IS NULL OR s.Date >= %(date_from)s)
     AND (%(date_to)s IS NULL OR s.Date <= %(date_to)s)
LEFT JOIN Style st ON st.S_ID = s.S_ID
LEFT JOIN (
    SELECT s2.SESH_ID, COUNT(b.M_ID) AS Booked
    FROM Session s2 LEFT JOIN Books b ON b.SESH_ID = s2.SESH_ID
    GROUP BY s2.SESH_ID
) sb ON sb.SESH_ID = s.SESH_ID
LEFT JOIN (
    SELECT SESH_ID, COUNT(*) AS Trainer_Count FROM Taught_By GROUP BY SESH_ID
) co ON co.SESH_ID = s.SESH_ID
GROUP BY t.T_ID, t.Fname, t.Lname
ORDER BY Fill_Pct DESC, Sessions DESC"""

C3_MONTHLY_REVENUE = """
-- C3: Monthly revenue by plan, with each plan's share of the month
-- Tables: Payment, Membership, Plan (uses window functions)
SELECT LEFT(p.Date, 7) AS Month,
       pl.Name AS Plan,
       COUNT(*) AS Payments,
       SUM(p.Amount) AS Revenue,
       SUM(SUM(p.Amount)) OVER (PARTITION BY LEFT(p.Date, 7)) AS Month_Total,
       ROUND(100 * SUM(p.Amount)
             / SUM(SUM(p.Amount)) OVER (PARTITION BY LEFT(p.Date, 7)), 1) AS Share_Pct
FROM Payment p
JOIN Membership ms ON ms.MS_ID = p.MS_ID
JOIN Plan pl ON pl.P_ID = ms.P_ID
WHERE (%(year)s IS NULL OR YEAR(p.Date) = %(year)s)
GROUP BY LEFT(p.Date, 7), pl.P_ID, pl.Name
ORDER BY Month DESC, Revenue DESC"""

C4_MEMBER_ENGAGEMENT = """
-- C4: Engagement of members with an active membership; flags members who
-- haven't booked a class recently. Tables: Member, Membership, Plan, Books,
-- Session, Style (uses CTEs and ROW_NUMBER)
WITH active AS (
    SELECT ms.M_ID, pl.Name AS Plan
    FROM Membership ms JOIN Plan pl ON pl.P_ID = ms.P_ID
    WHERE ms.Start_Date <= %(as_of)s
      AND (ms.End_Date IS NULL OR ms.End_Date >= %(as_of)s)
),
visits AS (
    SELECT b.M_ID, s.Date, st.Name AS Style
    FROM Books b
    JOIN Session s ON s.SESH_ID = b.SESH_ID
    JOIN Style st ON st.S_ID = s.S_ID
    WHERE s.Date <= %(as_of)s
),
favorite AS (
    SELECT M_ID, Style,
           ROW_NUMBER() OVER (PARTITION BY M_ID ORDER BY COUNT(*) DESC, Style) AS rn
    FROM visits
    GROUP BY M_ID, Style
)
SELECT m.M_ID, CONCAT(m.Fname, ' ', m.Lname) AS Member, a.Plan,
       COUNT(v.M_ID) AS Total_Classes,
       SUM(CASE WHEN v.Date > %(as_of)s - INTERVAL 30 DAY THEN 1 ELSE 0 END) AS Last_30_Days,
       MAX(v.Date) AS Last_Class,
       DATEDIFF(%(as_of)s, MAX(v.Date)) AS Days_Since,
       f.Style AS Favorite_Style,
       CASE WHEN MAX(v.Date) IS NULL THEN 'Never booked'
            WHEN DATEDIFF(%(as_of)s, MAX(v.Date)) > %(days)s THEN 'At risk'
            ELSE 'Engaged' END AS Status
FROM active a
JOIN Member m ON m.M_ID = a.M_ID
LEFT JOIN visits v ON v.M_ID = a.M_ID
LEFT JOIN favorite f ON f.M_ID = a.M_ID AND f.rn = 1
GROUP BY m.M_ID, m.Fname, m.Lname, a.Plan, f.Style
ORDER BY (MAX(v.Date) IS NULL) DESC, Days_Since DESC"""

C5_PLAN_VALUE = """
-- C5: How each plan performs: members, pricing, revenue and class usage
-- Tables: Plan, Membership, Payment, Books (uses RANK)
WITH active AS (
    SELECT ms.P_ID, ms.M_ID, ms.Locked_Fee
    FROM Membership ms
    WHERE ms.Start_Date <= %(as_of)s
      AND (ms.End_Date IS NULL OR ms.End_Date >= %(as_of)s)
),
revenue AS (
    SELECT ms.P_ID, SUM(p.Amount) AS Total
    FROM Payment p JOIN Membership ms ON ms.MS_ID = p.MS_ID
    WHERE p.Date <= %(as_of)s
    GROUP BY ms.P_ID
),
usage_ AS (
    SELECT a.P_ID, COUNT(b.SESH_ID) AS Bookings
    FROM active a
    LEFT JOIN Books b ON b.M_ID = a.M_ID
    GROUP BY a.P_ID
)
SELECT pl.P_ID, pl.Name AS Plan, pl.Monthly_Fee AS List_Fee,
       COUNT(a.M_ID) AS Active_Members,
       ROUND(AVG(a.Locked_Fee), 2) AS Avg_Locked_Fee,
       COALESCE(SUM(a.Locked_Fee), 0) AS Monthly_Recurring,
       COALESCE(r.Total, 0) AS Revenue_To_Date,
       COALESCE(u.Bookings, 0) AS Bookings_By_Active,
       ROUND(COALESCE(u.Bookings, 0) / NULLIF(COUNT(a.M_ID), 0), 1) AS Classes_Per_Member,
       RANK() OVER (ORDER BY COALESCE(r.Total, 0) DESC) AS Revenue_Rank
FROM Plan pl
LEFT JOIN active a ON a.P_ID = pl.P_ID
LEFT JOIN revenue r ON r.P_ID = pl.P_ID
LEFT JOIN usage_ u ON u.P_ID = pl.P_ID
GROUP BY pl.P_ID, pl.Name, pl.Monthly_Fee, r.Total, u.Bookings
ORDER BY Revenue_Rank"""

# ---------------------------------------------------------------------------
# Writes (inserts / updates / deletes)
# IDs are not AUTO_INCREMENT in our schema, so the app takes MAX(id)+1 inside
# the same transaction, locking the table's rows so two inserts can't collide.
# ---------------------------------------------------------------------------
NEXT_MEMBER_ID = "SELECT COALESCE(MAX(M_ID), 0) + 1 AS next_id FROM Member FOR UPDATE"
INSERT_MEMBER = """INSERT INTO Member (M_ID, Fname, Lname, Phone, Email)
VALUES (%(M_ID)s, %(Fname)s, %(Lname)s, %(Phone)s, %(Email)s)"""
UPDATE_MEMBER = """UPDATE Member SET Fname = %(Fname)s, Lname = %(Lname)s,
       Phone = %(Phone)s, Email = %(Email)s WHERE M_ID = %(M_ID)s"""
DELETE_MEMBER = "DELETE FROM Member WHERE M_ID = %(M_ID)s"

NEXT_MEMBERSHIP_ID = "SELECT COALESCE(MAX(MS_ID), 0) + 1 AS next_id FROM Membership FOR UPDATE"
PLAN_FEE = "SELECT Monthly_Fee FROM Plan WHERE P_ID = %(P_ID)s"
OVERLAPPING_MEMBERSHIP = """
SELECT MS_ID FROM Membership
WHERE M_ID = %(M_ID)s AND MS_ID <> %(MS_ID)s
  AND Start_Date <= COALESCE(%(End_Date)s, '9999-12-31')
  AND COALESCE(End_Date, '9999-12-31') >= %(Start_Date)s
LIMIT 1"""
INSERT_MEMBERSHIP = """INSERT INTO Membership (MS_ID, M_ID, P_ID, Start_Date, End_Date, Locked_Fee)
VALUES (%(MS_ID)s, %(M_ID)s, %(P_ID)s, %(Start_Date)s, %(End_Date)s, %(Locked_Fee)s)"""
UPDATE_MEMBERSHIP = """UPDATE Membership SET M_ID = %(M_ID)s, P_ID = %(P_ID)s, Start_Date = %(Start_Date)s,
       End_Date = %(End_Date)s, Locked_Fee = %(Locked_Fee)s WHERE MS_ID = %(MS_ID)s"""
DELETE_MEMBERSHIP = "DELETE FROM Membership WHERE MS_ID = %(MS_ID)s"

NEXT_SESSION_ID = "SELECT COALESCE(MAX(SESH_ID), 0) + 1 AS next_id FROM Session FOR UPDATE"
INSERT_SESSION = """INSERT INTO Session (SESH_ID, S_ID, Date, Start_Time, Length, Capacity)
VALUES (%(SESH_ID)s, %(S_ID)s, %(Date)s, %(Start_Time)s, %(Length)s, %(Capacity)s)"""
INSERT_TAUGHT_BY = "INSERT INTO Taught_By (SESH_ID, T_ID) VALUES (%(SESH_ID)s, %(T_ID)s)"
SESSION_BOOKING_COUNT = "SELECT COUNT(*) AS n FROM Books WHERE SESH_ID = %(SESH_ID)s"
DELETE_TAUGHT_BY = "DELETE FROM Taught_By WHERE SESH_ID = %(SESH_ID)s"
DELETE_SESSION = "DELETE FROM Session WHERE SESH_ID = %(SESH_ID)s"

# Booking runs these in one transaction. FOR UPDATE locks the session row so
# two staff can't both take the last spot at the same moment.
LOCK_SESSION = "SELECT SESH_ID, Date, Capacity FROM Session WHERE SESH_ID = %(SESH_ID)s FOR UPDATE"
MEMBER_ACTIVE_ON = """
SELECT COUNT(*) AS n FROM Membership
WHERE M_ID = %(M_ID)s AND Start_Date <= %(Date)s
  AND (End_Date IS NULL OR End_Date >= %(Date)s)"""
INSERT_BOOKING = """INSERT INTO Books (M_ID, SESH_ID, Booking_Date)
VALUES (%(M_ID)s, %(SESH_ID)s, %(Booking_Date)s)"""
DELETE_BOOKING = "DELETE FROM Books WHERE M_ID = %(M_ID)s AND SESH_ID = %(SESH_ID)s"

NEXT_PAYMENT_ID = "SELECT COALESCE(MAX(PAY_ID), 0) + 1 AS next_id FROM Payment FOR UPDATE"
INSERT_PAYMENT = """INSERT INTO Payment (PAY_ID, MS_ID, Date, Amount)
VALUES (%(PAY_ID)s, %(MS_ID)s, %(Date)s, %(Amount)s)"""
UPDATE_PAYMENT = """UPDATE Payment SET MS_ID = %(MS_ID)s, Date = %(Date)s, Amount = %(Amount)s
WHERE PAY_ID = %(PAY_ID)s"""
DELETE_PAYMENT = "DELETE FROM Payment WHERE PAY_ID = %(PAY_ID)s"
