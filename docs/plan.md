# What I set out to test

Written after looking at the development people and before scoring the held-back people. The results are in
[the README](../README.md).

## Question

A camera watches your hands while you do a task with a fixed order. You reach for the wrong thing.
Can it tell early enough for a beep to stop you, without beeping at correct reaches?

## Data

| Set | What it is | How it was recorded |
|---|---|---|
| Gear train, bins | People assembling a gear train, parts in fixed bins | Depth camera, 30 pictures a second, no markers |
| Gear train, table | The same job with parts lying loose, so the layout changes every time | Same |
| Printed sheet | People pointing at circles on a table | Marker tracking, 100 pictures a second |

The gear train sets decide the main results. The sheet is a different lab, task and sensor, and no model is
trained on it.

An ordinary webcam has no depth. The recordings do, so I can work out the flat picture a webcam would get from any
position: from the front, where the original camera stood, or from 1 m above the table. These are calculated views
of real movements, not real webcam video.

A third of the people in each set are held back. They are scored once, after the model and the alarm level
are fixed.

## What counts as a warning in time

The alarm has to come at least **0.35 s** before the touch:

- 0.25 s for the person to stop. Published averages for reaching run from 0.206 to 0.272 s.
- 0.10 s for the camera, the tracker and the sound.

"Touch" in the gear train sets is when the hand comes within 4 cm of where it ended up. That is early
rather than late, so it makes the test harder.

Nobody in these recordings was told to grab the wrong part. I use each reach twice: once with its real goal as
the allowed place, where any alarm is false, and once with every other place as the allowed one, where an alarm
is wanted. A real mistake may look different, for example slower or less certain. This test can't show that.

## The alarm

Every method turns the movement so far into a probability for each place. The alarm goes off when one wrong place
passes a set level. That level is chosen on the development people so that at most 5% of correct reaches
set it off.

## What changed after the development people

I first planned to use only the front view, and expected depth to matter little. Both were wrong. From the front the
network warned in time on about 11% of wrong reaches. The view from above gave about 24%. So the view from above became the
main setup, and the front view became a comparison (claim 3).

A network with memory did a little better than the small one (27.0% against 23.6% from above, with widely
overlapping intervals). I kept the small one because it is simpler to run in a browser.

## Claims

Each one is checked on the held-back people, with 95% intervals from resampling people.

1. **Learning beats the best rule.** The network warns in time on more wrong reaches than the best single rule, and the
   interval of the difference is above zero.
2. **It carries over.** On the printed sheet, which it never saw, the network names the right place at the halfway
   point more often than the best rule does.
3. **Above beats in front.** The same network, trained and tested on the view from above, warns in time more often than
   from the front.
4. **Slow looking fails.** With 2 pictures a second and 1 second to answer, as when sending pictures to an online
   model, fewer than 2% of wrong reaches get a warning in time.
5. **False alarms stay put.** On new people, the share of correct reaches that set off the alarm has an upper bound
   under 10%.
6. **Nearly every mistake is caught before the touch,** even if too late to stop the hand: the lower bound is over 90%.
