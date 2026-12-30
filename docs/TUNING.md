# Tuning & recipes

How to tune Speaker ID for your household, and the fuller Home Assistant automations. New here? Start with the
[README](../README.md).

## Recognition modes

The **Recognition mode** setting decides how voices get into the three slots.

| Mode | Learns by itself | Recognizes | Pick it when |
|---|---|---|---|
| **Automatic** (default) | yes — from ordinary requests | whoever it has learned | you want zero setup and don't mind the TV or a frequent guest eventually taking a slot |
| **Enrolled** | no | only voices you register | you want just the people of the house recognized — the TV, a baby and guests must stay `unknown` |

Switching mode **clears the auto-learn pool** (the unknown requests waiting to form a new voice). Enrolled voices
survive the switch; automatically-learned voices stay on disk but are ignored while in enrolled mode. Profiles are
per Echo, and **all** voices are forgotten if the voice model changes.

### Enrolling voices

Enrolment works in either mode, and an **enrolled voice is frozen** — ordinary requests never change it. Press
**Enroll voice N** (`enroll_N`), then speak **three** ordinary complete requests within **2 minutes**, watching the
statistics row count `1/3 → 2/3 → 3/3`. Press **Enroll voice N** again to cancel; it also cancels on expiry, a
restart, or a model change. Nothing is saved until the third request succeeds, so a cancel or a failure leaves any
previous voice in that slot untouched. No audio is kept.

A capture is **rejected** — the reason shows on the card, then you retry — when it is:

| Reason | Meaning |
|---|---|
| `too short` / `speech exceeds length limit` | under 1 s of speech, or longer than **Longest speech used** |
| `muted` / `incomplete request` / `missing audio` / `clipped audio` | the Echo didn't hand over clean, complete audio |
| `inconsistent voice` | doesn't sound like the captures already taken for this slot |
| `duplicate request` | the same request counted twice, or two captures almost identical |
| `matches another enrolled voice` / `ambiguous voice` | too close to a voice already enrolled in another slot |
| `below enrollment threshold` | the three captures together aren't strong enough to pass **Threshold** and **Learns above** |

The checks use the same **Threshold** and **Learns above** from the table below (plus a fixed 0.10 separation
margin), so raising those makes enrolment stricter too.

## Thresholds

The **likeness** is the number the plugin works with: 0 to 100, how close a request's voice print is to a voice's
samples. The two numbers you can set decide what it does with it.

| Setting | Default | What it decides | Higher | Lower |
|---|---|---|---|---|
| **Threshold** | 50 | The least likeness for a request to be given a voice. Below it the request is unknown. It is also the line for new voices: three alike unknown requests become a new voice only if none of them reaches it with a known voice | fewer wrong names, more unknown; a guest more easily gets a voice of their own | fewer unknown; a guest is more easily taken for someone you know |
| **Learns above** | 60 | The least likeness for a named request to become one of its voice's samples | learns more slowly, only from clear requests | learns faster, and a doubtful request may slip in |
| **Longest speech used** | 4 s | Speech beyond it is not used | a little surer, slower (about 0.7 s per s on an Echo Dot 5) | faster, a little less sure |
| Lead | 10, fixed | The best voice must be at least this far ahead of the next, or the request is unknown | | |

Keep **Learns above** at or over **Threshold**: a voice should learn only from requests it is sure of.

```
likeness  0 ─────────────── 30 ──────────── 50 ───────── 60 ─────────────── 100
          different people       unsure        named      named and learned
                                  │             │          │
                                  │         Threshold   Learns above
                                  └─ small households may move Threshold down here
```

Which values suit your home:

| Household | Threshold | Learns above | Why |
|---|---|---|---|
| Two or more adults, guests now and then | **50** (default) | **60** (default) | a balance between wrong names and unknown |
| An adult and a child, nobody else | 30–40 | 55–60 | their voices are far apart, while a child's short commands score low (35–55): a lower Threshold names nearly all of them and still keeps the two apart |
| Two alike voices (siblings, a parent and a grown-up child) | 55–60 | 65–70 | the voices are close: ask for more likeness; expect more unknown |

Change one number at a time and watch **last: …, likeness** on the card for a day before the next.
If a voice keeps getting wrong names, **Forget voice N** and let it learn again with a higher Threshold.

## Automations

Beyond the [greet recipe in the README](../README.md#greet-a-person-when-it-is-their-turn), two more. Written for an
Echo called `my_echo` with the plugin as number `1`: put in your own ids from the
[entities table](../README.md#in-home-assistant).

> [!NOTE]
> The answer comes 1–3 s after the request ends, often while the reply already plays. Use it for what comes next,
> not to change the reply to that very request.

### Greet by name with the `speaker` sensor

The `speaker` sensor holds the **name** of the last person (or `unknown`), so one automation covers everyone
instead of one per voice sensor.

```yaml
alias: "Speaker ID: greet by name"
triggers:
  - trigger: state
    entity_id: sensor.my_echo_plugin_1_speaker_id_speaker
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.state not in ['unknown', 'unavailable', ''] }}"
actions:
  - action: assist_satellite.announce
    target:
      entity_id: assist_satellite.my_echo_assist_satellite
    data:
      message: "Hi {{ trigger.to_state.state }}"
mode: single
```

> [!NOTE]
> `speaker` changes only when the **person** changes, so this fires once per new speaker, not on every request.
> To act on **every** request (even the same person twice in a row), trigger on the `statistics` sensor instead
> and read `sensor.my_echo_plugin_1_speaker_id_speaker` inside the automation.

### Count every request of each person

The statistics row changes after **every** judged request, so it fires each time, even when the same person speaks
twice. One `counter` helper per voice.

```yaml
alias: "Speaker ID: count requests"
triggers:
  - trigger: state
    entity_id: sensor.my_echo_plugin_1_speaker_id_statistics
actions:
  - choose:
      - conditions:
          - condition: state
            entity_id: binary_sensor.my_echo_plugin_1_speaker_id_voice_1
            state: "on"
        sequence:
          - action: counter.increment
            target:
              entity_id: counter.requests_voice_1
      - conditions:
          - condition: state
            entity_id: binary_sensor.my_echo_plugin_1_speaker_id_voice_2
            state: "on"
        sequence:
          - action: counter.increment
            target:
              entity_id: counter.requests_voice_2
mode: queued
```

### Quieter for the child

Voice 2 is the child: the Echo turns down when they speak, and back up when anyone else does.

```yaml
alias: "Speaker ID: child's volume"
triggers:
  - trigger: state
    entity_id: binary_sensor.my_echo_plugin_1_speaker_id_voice_2
    to:
      - "on"
      - "off"
actions:
  - action: media_player.volume_set
    target:
      entity_id: media_player.my_echo
    data:
      volume_level: "{{ 0.4 if trigger.to_state.state == 'on' else 0.7 }}"
mode: restart
```
