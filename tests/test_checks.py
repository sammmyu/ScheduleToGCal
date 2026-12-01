"""Fast tests for the plain-code parts: the checks, the rule step and the event builder. No model needed.

    python -m unittest discover tests
"""
import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from checks import BLOCK, WARN, apply_rules, check, preview, review, time_slots, times_in  # noqa: E402
from extract import Event, Extraction  # noqa: E402

TODAY = dt.date(2026, 11, 22)


def ev(source, date, start='19:30', end='22:30', type_='Rehearsal'):
    return Event(source=source, date=date, start=start, end=end, type=type_)


def run(text, *events, unclear=(), today=TODAY):
    return check(text, Extraction(events=list(events), unclear=list(unclear)), today)


def messages(report, level):
    return [p.message for p in report.problems if p.level == level]


class SourceAndDateChecks(unittest.TestCase):
    def test_clean_event_passes(self):
        text = '6th December 7:30pm - 10:30pm'
        r = run(text, ev(text, '2026-12-06'))
        self.assertEqual(r.problems, [])

    def test_source_not_in_text_blocks(self):
        r = run('6th December 7:30pm - 10:30pm', ev('7th December 7:30pm - 10:30pm', '2026-12-07'))
        self.assertTrue(any('not in what you pasted' in m for m in messages(r, BLOCK)))

    def test_source_match_ignores_case_spacing_and_dash_style(self):
        text = '15th September 2027 - 3pm- 5pm - Perf 1'
        r = run(text, ev('15TH SEPTEMBER 2027 – 3pm - 5pm - perf 1', '2027-09-15', '15:00', '17:00', 'Performance'))
        self.assertEqual(messages(r, BLOCK), [])

    def test_unreal_date_blocks(self):
        r = run('31st November 7:30pm - 10:30pm', ev('31st November 7:30pm - 10:30pm', '2026-11-31'))
        self.assertTrue(any('not a real date' in m for m in messages(r, BLOCK)))

    def test_wrong_day_blocks(self):
        text = '6th December 7:30pm - 10:30pm'
        r = run(text, ev(text, '2026-12-07'))
        self.assertIn('The day number 7 is not in the line.', messages(r, BLOCK))

    def test_time_digits_do_not_count_as_the_day(self):
        text = '6th December 7:30pm - 10:30pm'
        r = run(text, ev(text, '2026-12-07'))   # 7 appears only as 7:30
        self.assertTrue(messages(r, BLOCK))

    def test_wrong_month_blocks(self):
        text = '6th December 7:30pm - 10:30pm'
        r = run(text, ev(text, '2026-11-06'))
        self.assertTrue(any('Nov is not the month' in m for m in messages(r, BLOCK)))

    def test_numeric_dates_are_day_first(self):
        text = '04/02/2027\tThu\t7.00pm – 9.30pm\tRehearsal'
        self.assertEqual(messages(run(text, ev(text, '2027-02-04', '19:00', '21:30')), BLOCK), [])
        self.assertTrue(messages(run(text, ev(text, '2027-04-02', '19:00', '21:30')), BLOCK))

    def test_year_in_line_must_match(self):
        text = '18th September 2024 - 7:30 - 10:30'
        r = run(text, ev(text, '2025-09-18'), today=dt.date(2024, 8, 20))
        self.assertTrue(any('year 2025' in m for m in messages(r, BLOCK)))

    def test_month_from_heading(self):
        text = 'FEBRUARY\nSaturday 13th 10am-4pm Act 1 blocking\n\nMARCH\nSat 13th 2pm-4:45pm Matinee'
        ok = run(text, ev('Saturday 13th 10am-4pm Act 1 blocking', '2027-02-13', '10:00', '16:00'),
                 ev('Sat 13th 2pm-4:45pm Matinee', '2027-03-13', '14:00', '16:45', 'Performance'))
        self.assertEqual(messages(ok, BLOCK), [])
        bad = run(text, ev('Saturday 13th 10am-4pm Act 1 blocking', '2027-03-13', '10:00', '16:00'))
        self.assertTrue(any('heading' in m for m in messages(bad, BLOCK)))

    def test_multi_line_source_from_a_pdf(self):
        text = 'Mon 1 Mar\n6:30 – 9:30\nAct 1 music call\n\nWed 3 Mar\n6:30 – 9:30\nAct 2 music call'
        r = run(text, ev('Mon 1 Mar\n6:30 – 9:30\nAct 1 music call', '2027-03-01', '18:30', '21:30'),
                ev('Wed 3 Mar\n6:30 – 9:30\nAct 2 music call', '2027-03-03', '18:30', '21:30'))
        self.assertEqual(messages(r, BLOCK), [])
        self.assertFalse(any('made no event' in m for m in messages(r, WARN)))

    def test_no_events_blocks(self):
        self.assertTrue(messages(run('nothing here'), BLOCK))


class Warnings(unittest.TestCase):
    def test_weekday_mismatch_warns(self):
        text = 'Tue 7 December 7:30pm - 10:30pm'   # 7 Dec 2026 is a Monday
        r = run(text, ev(text, '2026-12-07'))
        self.assertTrue(any('Wrong year?' in m for m in messages(r, WARN)))

    def test_far_date_warns(self):
        text = '6th December 2029 7:30pm - 10:30pm'
        r = run(text, ev(text, '2029-12-06'))
        self.assertTrue(any('18 months' in m for m in messages(r, WARN)))

    def test_no_ampm_warns(self):
        text = '18th December - 7:30 - 10:30'
        r = run(text, ev(text, '2026-12-18'))
        self.assertTrue(any('no am/pm' in m for m in messages(r, WARN)))
        self.assertFalse(r.flagged(0))   # listed under the table, but no "!" on the row

    def test_invented_time_warns(self):
        text = '18th December 7:30pm - 10:30pm'
        r = run(text, ev(text, '2026-12-18', '18:00', '22:30'))
        self.assertTrue(any('start time 18:00' in m for m in messages(r, WARN)))

    def test_skipped_line_warns(self):
        text = '6th December 7:30pm - 10:30pm\n8th December 7:30pm - 10:30pm\nCall 0491 570 156'
        r = run(text, ev('6th December 7:30pm - 10:30pm', '2026-12-06'))
        skipped = [m for m in messages(r, WARN) if 'made no event' in m]
        self.assertEqual(len(skipped), 1)
        self.assertIn('8th December', skipped[0])

    def test_unclear_line_counts_as_covered(self):
        text = '6th December 7:30pm - 10:30pm\nExtra call the week of the 14th, TBC'
        r = run(text, ev('6th December 7:30pm - 10:30pm', '2026-12-06'), unclear=['Extra call the week of the 14th, TBC'])
        self.assertFalse(any('made no event' in m for m in messages(r, WARN)))
        self.assertTrue(any('could not read' in m for m in messages(r, WARN)))

    def test_duplicate_warns(self):
        text = '6th December 7:30pm - 10:30pm'
        r = run(text, ev(text, '2026-12-06'), ev(text, '2026-12-06'))
        self.assertTrue(any('Duplicate' in m for m in messages(r, WARN)))

    def test_merged_double_call_warns(self):
        text = '30 January 2-5pm & 6pm - 9pm (double call)'
        r = run(text, ev(text, '2027-01-30', '14:00', '21:00'))
        self.assertTrue(any('merged' in m for m in messages(r, WARN)))
        r = run(text, ev(text, '2027-01-30', '14:00', '17:00'), ev(text, '2027-01-30', '18:00', '21:00'))
        self.assertFalse(any('merged' in m for m in messages(r, WARN)))

    def test_one_time_range_for_several_dates_is_not_merged(self):
        text = 'Mon 7, Wed 9 and Fri 11 December, 7-9:30pm'
        r = run(text, *(ev(text, f'2026-12-{d:02d}', '19:00', '21:30') for d in (7, 9, 11)))
        self.assertFalse(any('merged' in m for m in messages(r, WARN)))

    def test_end_before_start_warns(self):
        text = '6th December 10:30pm - 12:30am'
        r = run(text, ev(text, '2026-12-06', '22:30', '00:30'))
        self.assertTrue(any('ending the next day' in m for m in messages(r, WARN)))


class Rules(unittest.TestCase):
    def test_small_hour_without_ampm_becomes_pm(self):
        text = 'Sat 20 Mar\n2:00 – 5:00\nPerformance 2 (matinee)'
        fixed, changes = apply_rules(text, Extraction(events=[ev(text, '2027-03-20', '02:00', '17:00', 'Performance')], unclear=[]), TODAY)
        self.assertEqual(fixed.events[0].start, '14:00')
        self.assertEqual(len(changes), 1)

    def test_am_time_is_left_alone(self):
        text = '20 March 6am - 8am'
        fixed, changes = apply_rules(text, Extraction(events=[ev(text, '2027-03-20', '06:00', '08:00')], unclear=[]), TODAY)
        self.assertEqual(fixed.events[0].start, '06:00')
        self.assertEqual(changes, [])

    def test_type_without_its_word_becomes_rehearsal(self):
        text = '6th October 7:30pm - 10:30pm'
        fixed, changes = apply_rules(text, Extraction(events=[ev(text, '2027-10-06', type_='Performance')], unclear=[]), TODAY)
        self.assertEqual(fixed.events[0].type, 'Rehearsal')
        self.assertEqual(len(changes), 1)

    def test_type_word_in_heading_is_kept(self):
        text = 'Concerts (Ashworth Town Hall):\nFriday 18 December 7:30pm–10pm'
        e = ev('Friday 18 December 7:30pm–10pm', '2026-12-18', '19:30', '22:00', 'Concert')
        fixed, changes = apply_rules(text, Extraction(events=[e], unclear=[]), TODAY)
        self.assertEqual(fixed.events[0].type, 'Concert')
        self.assertEqual(changes, [])

    def test_heading_in_another_paragraph_does_not_count(self):
        text = 'Concerts are listed below.\n\n6th October 7:30pm - 10:30pm'
        e = ev('6th October 7:30pm - 10:30pm', '2026-10-06', type_='Concert')
        fixed, _ = apply_rules(text, Extraction(events=[e], unclear=[]), TODAY)
        self.assertEqual(fixed.events[0].type, 'Rehearsal')

    def test_same_start_and_end_gets_three_hours(self):
        text = '7 February 1pm - Performance 3'
        e = ev(text, '2027-02-07', '13:00', '13:00', 'Performance')
        fixed, changes = apply_rules(text, Extraction(events=[e], unclear=[]), TODAY)
        self.assertEqual(fixed.events[0].end, '16:00')
        self.assertTrue(any('3 hours' in p.message for p in changes))

    def test_assumed_end_stops_at_the_next_call(self):
        text = 'CONCERT DAY: Sunday 25th July\nSound check 11.30am\nConcert Starts: 2pm'
        sound = ev('CONCERT DAY: Sunday 25th July\nSound check 11.30am', '2027-07-25', '11:30', '14:30', 'Sound Check')
        concert = ev('CONCERT DAY: Sunday 25th July\nConcert Starts: 2pm', '2027-07-25', '14:00', '17:00', 'Concert')
        fixed, changes = apply_rules(text, Extraction(events=[sound, concert], unclear=[]), TODAY)
        self.assertEqual(fixed.events[0].end, '14:00')
        self.assertEqual(fixed.events[1].end, '17:00')
        self.assertTrue(any('next call' in p.message for p in changes))

    def test_end_from_the_line_is_not_cut_short(self):
        text = '06/02/2027 1.00pm – 3.30pm Sound check\n06/02/2027 3.00pm – 5.00pm Concert'
        a = ev('06/02/2027 1.00pm – 3.30pm Sound check', '2027-02-06', '13:00', '15:30', 'Sound Check')
        b = ev('06/02/2027 3.00pm – 5.00pm Concert', '2027-02-06', '15:00', '17:00', 'Concert')
        fixed, changes = apply_rules(text, Extraction(events=[a, b], unclear=[]), TODAY)
        self.assertEqual(fixed.events[0].end, '15:30')
        self.assertEqual(changes, [])

    def test_wrong_end_is_taken_from_the_range_in_the_line(self):
        text = '30 January 2-5pm & 6pm - 9pm (double call)'
        events = [ev(text, '2027-01-30', '14:00', '16:00'), ev(text, '2027-01-30', '18:00', '21:00')]
        fixed, changes = apply_rules(text, Extraction(events=events, unclear=[]), TODAY)
        self.assertEqual([(e.start, e.end) for e in fixed.events], [('14:00', '17:00'), ('18:00', '21:00')])
        self.assertEqual(len(changes), 1)

    def test_time_read_as_an_end_becomes_the_start(self):
        # The model took "3pm" as the end of the first call and made up a start.
        text = 'Tech & Performance - Friday 15th January 3pm, Performance 7pm - Lyric'
        events = [ev(text, '2027-01-15', '11:00', '15:00'), ev(text, '2027-01-15', '19:00', '19:00', 'Performance')]
        fixed, changes = apply_rules(text, Extraction(events=events, unclear=[]), TODAY)
        self.assertEqual([(e.start, e.end) for e in fixed.events], [('15:00', '18:00'), ('19:00', '22:00')])
        self.assertTrue(any('changed from 11:00 to 15:00' in p.message for p in changes))

    def test_made_up_start_takes_the_unused_time(self):
        text = 'Sound check 5:30pm then concert 7:30pm - Sunday 20th December'
        events = [ev(text, '2026-12-20', '17:30', '21:30', 'Sound Check'), ev(text, '2026-12-20', '21:30', '21:30', 'Concert')]
        fixed, _ = apply_rules(text, Extraction(events=events, unclear=[]), TODAY)
        self.assertEqual([(e.start, e.end) for e in fixed.events], [('17:30', '19:30'), ('19:30', '22:30')])

    def test_made_up_start_is_left_alone_when_unclear(self):
        # Two times nobody starts at, or two events with made-up starts: no way to tell which is which.
        text = 'Sat 12th 2pm, 4pm and 6pm'
        e = ev(text, '2026-12-12', '12:00', '14:00')
        fixed, _ = apply_rules(text, Extraction(events=[e], unclear=[]), TODAY)
        self.assertEqual(fixed.events[0].start, '12:00')
        text = 'Sat 12th 2pm and 6pm'
        events = [ev(text, '2026-12-12', '12:00', '14:00'), ev(text, '2026-12-12', '15:00', '18:00')]
        fixed, _ = apply_rules(text, Extraction(events=events, unclear=[]), TODAY)
        self.assertEqual([e.start for e in fixed.events], ['12:00', '15:00'])

    def test_range_start_is_not_guessed(self):
        text = '12 December 7-10pm'
        fixed, _ = apply_rules(text, Extraction(events=[ev(text, '2026-12-12', '18:00', '22:00')], unclear=[]), TODAY)
        self.assertEqual(fixed.events[0].start, '18:00')

    def test_no_year_means_the_next_one_from_today(self):
        text = '14 December 7:30 - 10:30pm\n11 January 7:30 - 10:30pm'
        events = [ev('14 December 7:30 - 10:30pm', '2027-12-14'), ev('11 January 7:30 - 10:30pm', '2028-01-11')]
        fixed, changes = apply_rules(text, Extraction(events=events, unclear=[]), TODAY)
        self.assertEqual([e.date for e in fixed.events], ['2026-12-14', '2027-01-11'])
        self.assertEqual(len(changes), 2)

    def test_year_from_a_subject_line_is_kept(self):
        text = 'Subject: Messiah 2028\n14 December 7:30 - 10:30pm'
        e = ev('14 December 7:30 - 10:30pm', '2028-12-14')
        fixed, changes = apply_rules(text, Extraction(events=[e], unclear=[]), TODAY)
        self.assertEqual(fixed.events[0].date, '2028-12-14')
        self.assertEqual(changes, [])

    def test_review_sorts_by_date_and_keeps_row_numbers_right(self):
        text = '14 December 7:30 - 10:30pm\n6th October 7:30pm - 10:30pm'
        events = [ev('14 December 7:30 - 10:30pm', '2026-12-14'), ev('6th October 7:30pm - 10:30pm', '2026-10-06', type_='Performance')]
        fixed, report = review(text, Extraction(events=events, unclear=[]), TODAY)
        self.assertEqual([e.date for e in fixed.events], ['2026-12-14', '2027-10-06'])
        type_change = next(p for p in report.problems if 'changed from Performance' in p.message)
        self.assertEqual(type_change.event, 1)

    def test_review_reports_changes_as_warnings(self):
        text = '6th October 7:30pm - 10:30pm'
        _, report = review(text, Extraction(events=[ev(text, '2026-10-06', type_='Performance')], unclear=[]), TODAY)
        self.assertTrue(any('changed from Performance' in m for m in messages(report, WARN)))


class Times(unittest.TestCase):
    def test_times_in(self):
        self.assertIn('19:00', times_in('7-9:30pm'))
        self.assertIn('21:30', times_in('7-9:30pm'))
        self.assertIn('15:00', times_in('3pm- 5pm'))
        self.assertIn('19:00', times_in('7.00pm – 9.30pm'))
        self.assertIn('13:00', times_in('10:00 - 1:00'))

    def test_time_slots(self):
        self.assertEqual(time_slots('30 January 2-5pm & 6pm - 9pm (double call) debugger eval code:1:108'), 2)
        self.assertEqual(time_slots('26th August 2024 - 7:30 - 10:30'), 1)
        self.assertEqual(time_slots('1.  Sunday 9 August 2.00 - 5.00 pm Rehearsal'), 1)
        self.assertEqual(time_slots('Sound check 11.30am\nConcert Starts: 2pm'), 2)
        self.assertEqual(time_slots('14/01/2027\tThu\t7.00pm – 9.30pm\tRehearsal'.replace('–', '-')), 1)
        self.assertEqual(time_slots('Thursday 17th June'), 0)


class Preview(unittest.TestCase):
    def test_preview_shows_rows_and_warnings(self):
        text = '6th December 7:30pm - 10:30pm\n8th December 7:30pm - 10:30pm'
        extraction = Extraction(events=[ev('6th December 7:30pm - 10:30pm', '2026-12-06')], unclear=[])
        out = preview(extraction, check(text, extraction, TODAY), width=120)
        self.assertIn('Sun  6 Dec 2026', out)
        self.assertIn('made no event', out)


class BuildEvent(unittest.TestCase):
    def setUp(self):
        import main
        self.build = main.build_event

    def test_title_and_times(self):
        body = self.build('La Bohème', ev('18th September 2024 - 7:30 - 10:30 - Perf 2 Boheme', '2024-09-18',
                                          '19:30', '22:30', 'Performance'))
        self.assertEqual(body['summary'], 'La Bohème - Performance')   # name and type only, no notes
        self.assertEqual(body['start']['dateTime'], '2024-09-18T19:30:00+10:00')
        self.assertEqual(body['end']['dateTime'], '2024-09-18T22:30:00+10:00')
        self.assertEqual(body['colorId'], '6')

    def test_daylight_saving_starts_that_day(self):
        # Clocks go forward at 2am on Sunday 3 October 2027, so a 7:30pm event is at +11:00.
        body = self.build('X', ev('x', '2027-10-03', '19:30', '22:30'))
        self.assertEqual(body['start']['dateTime'], '2027-10-03T19:30:00+11:00')
        # The night before is still AEST, even for an event that runs past midnight (before 2am).
        body = self.build('X', ev('x', '2027-10-02', '22:30', '00:30'))
        self.assertEqual(body['start']['dateTime'], '2027-10-02T22:30:00+10:00')
        self.assertEqual(body['end']['dateTime'], '2027-10-03T00:30:00+10:00')

    def test_daylight_saving_ends_that_day(self):
        # Clocks go back at 3am on Sunday 4 April 2027, so a 7:30pm event is at +10:00,
        # and one the day before is still at +11:00.
        body = self.build('X', ev('x', '2027-04-04', '19:30', '22:30'))
        self.assertEqual(body['start']['dateTime'], '2027-04-04T19:30:00+10:00')
        self.assertEqual(body['end']['dateTime'], '2027-04-04T22:30:00+10:00')
        body = self.build('X', ev('x', '2027-04-03', '19:30', '22:30'))
        self.assertEqual(body['start']['dateTime'], '2027-04-03T19:30:00+11:00')

    def test_past_midnight_ends_next_day(self):
        body = self.build('X', ev('x', '2026-12-06', '22:30', '00:30'))
        self.assertEqual(body['end']['dateTime'], '2026-12-07T00:30:00+11:00')


if __name__ == '__main__':
    unittest.main()
