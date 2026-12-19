import test_env
import unittest
from datetime import date
from jeehub.sources import estimate
from jeehub.schedule import blocks
from jeehub.notices import dates,apply
from jeehub.store import connect

class DeskTests(unittest.TestCase):
    def test_estimates_differ(self):
        simple=estimate({"text":"Define the coefficient of friction."})
        complex=estimate({"text":"Evaluate the definite integral and determine its maximum value."})
        self.assertLess(simple["minutes"],complex["minutes"])
        self.assertLess(simple["working"],complex["working"])
    def test_schedule_uses_estimates(self):
        b=blocks([{"subject":"Physics","minutes":6},{"subject":"Physics","minutes":1.5}])
        self.assertEqual(b["blocks"][0]["minutes"],7.5)
    def test_explicit_reschedule(self):
        d=connect()
        d.execute("DELETE FROM events WHERE id='desk-test'")
        d.execute("CREATE TABLE IF NOT EXISTS schedule_notices(id TEXT PRIMARY KEY,sent TEXT,text TEXT,state TEXT,detail TEXT)")
        d.execute("DELETE FROM schedule_notices WHERE id='desk-notice'")
        d.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?)",
                  ("desk-test","2030-01-01","class","Mathematics",None,"15:30","16:30","test","telegram","2030-01-01"))
        text="Today's Mathematics class has been rescheduled to tomorrow. Timing remains the same."
        self.assertTrue(apply(d,"desk-notice","2030-01-01T10:00:00+05:30",text))
        row=d.execute("SELECT day,start FROM events WHERE id='desk-test'").fetchone()
        self.assertEqual(tuple(row),("2030-01-02","15:30"))
        self.assertFalse(apply(d,"desk-notice","2030-01-01T10:00:00+05:30",text))
        d.commit();d.close()
    def test_dates(self):
        self.assertEqual(dates("today and tomorrow","2030-01-01T10:00:00+05:30")[1][1],date(2030,1,2))

    def test_actual_reschedule_date_and_time(self):
        from jeehub.notices import destination_times
        text=("Math lecture scheduled for tomorrow, December 19th, has been shifted "
              "to Thursday, December 31st. The time will be from 02:00 PM to 05:30 PM "
              "on Thursday, December 31st. There will be no lecture tomorrow.")
        found=dates(text,"2026-12-18T11:09:50+00:00")
        self.assertEqual([d for _,d in found],[date(2026,12,19),date(2026,12,31)])
        self.assertEqual(destination_times(text),("14:00","17:30"))

    def test_reconcile_existing_destination(self):
        d=connect()
        d.execute("DELETE FROM events WHERE id='desk-destination'")
        d.execute("CREATE TABLE IF NOT EXISTS schedule_notices(id TEXT PRIMARY KEY,sent TEXT,text TEXT,state TEXT,detail TEXT)")
        d.execute("DELETE FROM schedule_notices WHERE id='desk-destination-notice'")
        d.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?)",
          ("desk-destination","2031-01-03","class","Mathematics",None,"15:30","19:00","manual","manual","2030-01-01"))
        text="Mathematics class tomorrow has been shifted to 3 January. Timing is from 2 PM to 5 PM."
        self.assertTrue(apply(d,"desk-destination-notice","2031-01-01T10:00:00+05:30",text))
        r=d.execute("SELECT start,end FROM events WHERE id='desk-destination'").fetchone()
        self.assertEqual(tuple(r),("14:00","17:00"))
        d.commit();d.close()

    def test_schedule_never_uses_blocked_hours(self):
        qs=[{"subject":s,"minutes":5} for s in ("Physics","Chemistry","Mathematics") for _ in range(20)]
        result=blocks(qs)
        self.assertFalse(result["fits"])
        self.assertTrue(all(b["end"]<="06:00" for b in result["blocks"]))
        self.assertEqual(result["total_minutes"],300)
        self.assertEqual(sum(b["count"] for b in result["blocks"])+
                         sum(b["count"] for b in result["unscheduled"]),60)
