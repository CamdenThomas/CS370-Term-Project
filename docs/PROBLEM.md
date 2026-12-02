# Problem memo — carwatch (Camden Thomas, Lance Baron)

## The user

Our user is anyone who drives a modern car, owns no scan tool, and has no way to know how
the car is doing between services. Every car sold in the United States since 1996 has a
sensor on nearly everything that matters, but the only thing that ever reads them for its
owner is the check-engine light, and it speaks up only once something has already gone
wrong. What that owner wants is simple: something that knows how *their* car normally
behaves and says when it starts acting differently, before a small problem becomes a
breakdown. Our first user is Camden, whose daily car is a 2008 Subaru Forester: the
device is built, installed and measured in that car first. Because it learns whichever car
it is plugged into, nothing in it is the Forester's; Lance's 2015 Honda CR-V EX-L is the
second car it is meant for.

## The problem

Every modern engine reports what it is doing through its OBD2 port: coolant temperature,
air intake, fuel trims, oxygen sensors, RPM, load and more. Nothing in the car watches those
numbers over time, however, and nothing knows what normal looks like for this particular
engine. As a result, a slowly developing fault, such as a small vacuum leak, a lazy
thermostat or a sensor going bad, can sit inside the "acceptable" range for weeks before it
crosses the one threshold that lights the dashboard. What is missing is a device that
records that data continuously, learns this car's normal, and flags strange behavior early
enough to act on it, before the check-engine light of doom puts its owner on an hour-long
bus ride.

## Why a device

The signal we are after only shows up across many drives, and it is only interpretable with
the cold starts, the short trips and the long pulls, *all* of them, not just the drives
someone remembered to open an app for. A phone app is present only for the trips its owner
thought to record, which is a biased sample of exactly the behavior we are trying to learn.
Moreover, the interesting moment is never the moment anyone is looking: it is the third cold
start of a February week, when warm-up took ninety seconds longer than it did in January,
and nobody is holding a phone then. The device, by contrast, is already in the car, awake
at key-on and recording before anyone has decided anything is wrong. Finally, the data
stays in the car, with no account, no upload and no company holding a log of everywhere
this person drove.

## The sensors

The device reads every Mode 01 sensor the car publishes through its OBD2 port, including
coolant temperature, intake air temperature, MAP, short- and long-term fuel trims, O2, RPM
and engine load. These sensors cooperate rather than merely coexist, because **no one of
them means anything alone.** Fuel trim, for example, is only interpretable against load,
and coolant temperature only points at the cooling system once ambient temperature and load
have been accounted for. The device therefore learns how the sensors normally move
*together* at each operating point, with statistics we write ourselves rather than a
trained model, and a fault shows up as a broken partnership that no single threshold
could see. That same pattern also suggests *where* the fault is: cooling,
air/fuel mixture, or a sensor that has stopped making sense. The same idea checks the
sensors themselves: after the car has sat for hours, its coolant, intake-air and ambient-air
sensors should all read the same temperature at key-on, so when one of the three disagrees
with the other two, that sensor is the suspect.

## The mechanisms

Our first choice is **mechanism D, custom append-only storage with crash consistency**,
because the power disappears every time the key turns off. The box has no stored energy,
so every key-off cuts it mid-write, and the storage layer must recover a torn tail at every
boot. We pair it with
**mechanism E, a multi-process architecture with a supervisor**, because a recorder that
dies silently has harmed its owner, who believes it is still on duty; running capture,
storage and analysis as separate processes means a crash in the analysis cannot take the
recording down with it.

## The risk

The primary risk, named honestly, is learning time: the device knows nothing about an
operating point until it has seen enough of the car's normal driving there, and our
measured run is one 48-hour soak, so its baselines cover days of one car where a real
owner would give it months. The second risk is the
OBD2 protocol itself: each manufacturer implements it a little differently, a car may
not publish every sensor we would like, and some signals may be impossible to decode
because the manufacturer keeps their meaning proprietary. Finally, the scope is large for
one semester, so we are building an honest first draft of the idea, one car at a time,
one Bluetooth adapter and one Pi, rather than a finished product.
