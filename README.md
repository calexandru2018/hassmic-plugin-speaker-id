# Speaker ID

**Tells Home Assistant who just spoke to your Echo, and learns the voices by itself.**

A plugin for [echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist) (hassmic). After every request
("Alexa, turn on the light") it compares the voice with the voices it has heard before and turns on
`Voice 1`, `Voice 2` or `Voice 3` in Home Assistant. There is no enrolment and nothing to train: the household
talks to the Echo as always, and the voices sort themselves out. It runs on the Echo; the audio never leaves it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/overview-dark.svg">
  <img alt="A request goes from the Echo to Home Assistant as always. hassmic hands Speaker ID a one-way copy of its audio. On the Echo, Speaker ID cuts the silence, makes a voice print with ECAPA-TDNN and compares it with up to 8 samples of each of three voices. Home Assistant gets Voice 1, 2 or 3 turned on, and the plugin's card shows the statistics." src="docs/img/overview-light.svg">
</picture>

> **More:** [Tuning & recipes](docs/TUNING.md) — thresholds and more automations · [Building & CI](docs/BUILD.md) — build, test and the checks.

## What you get

|                                              |                                                                        |
|----------------------------------------------|------------------------------------------------------------------------|
| Who spoke the last request                   | ✅ `Voice 1`, `Voice 2`, `Voice 3` in Home Assistant (on/off)           |
| Enrolment, training, recordings              | – none: it learns from the requests themselves                         |
| New person in the house                      | ✅ becomes the next free voice after three requests that sound alike    |
| A voice that changes (a cold, a child growing up) | ✅ every clear request refreshes that voice's samples             |
| Names                                        | ✅ "Voice 1 name" … on the plugin's card                               |
| Statistics                                   | ✅ on the plugin's card: requests, known, unknown, per voice, the last  |
| Runs on                                      | the Echo itself; no network, no cloud, no Home Assistant add-on        |
| Time per request (Echo Dot 5)                | about 0.7 s for each second of speech: 1–3 s after the request ends    |

|    | Tried on                          |                                                          |
|----|-----------------------------------|----------------------------------------------------------|
| ✅ | Echo Dot 5th gen (`cannoli`)      | since 27 November 2026, an adult and a child             |
| 🧪 | every other model hassmic runs on | builds for all of them (ARMv7); slower CPUs answer later |

## How it works

1. hassmic gives the plugin a one-way copy of each request's audio (`request.audio`): from the wake word to the end
   of the request, exactly what Home Assistant gets. The plugin cannot change, delay or answer a request.
2. The silence before and after the speech is cut off; at most 4 s of speech are used ("Longest speech used").
   Under 1 s of speech the request is "too short" and not judged. A request whose audio arrived incomplete is not
   judged either.
3. [ECAPA-TDNN](https://huggingface.co/Wespeaker/wespeaker-voxceleb-ecapa-tdnn512) (WeSpeaker, trained on VoxCeleb)
   turns the speech into a voice print: 192 numbers that are close for the same voice and far apart for different
   ones, whatever the words. The model runs in plain C inside the plugin.
4. The voice print is compared with up to 8 samples of each voice. The **likeness** with a voice is the mean of its
   two nearest samples, as a number from 0 to 100. It is not a probability: two takes of the same person usually
   score 55–85, two different people usually under 30.
5. The best voice wins if its likeness reaches the **Threshold** and it is at least 10 points ahead of the next
   voice. If it also reaches **Learns above**, the request becomes one of that voice's samples (in place of the
   oldest when there are 8; a near copy of a sample only refreshes it).
6. Anything else is **unknown**. Unknown requests are kept (8 at most). When three of them sound alike, they become a
   new voice in the next free place, unless they also resemble a voice it knows (then they are the same person,
   said differently, and are dropped).

**Two modes.** The above is **automatic** mode (the default): it learns voices by itself. In **enrolled** mode it
recognizes *only* voices you register yourself (see [Recognition mode and enrolling voices](#recognition-mode-and-enrolling-voices))
and never learns anyone else — so the TV, guests and anyone unenrolled always stay `unknown`.

See [Tuning & recipes](docs/TUNING.md) for the modes, the thresholds and how to set them for your household.

## Install

1. On the Echo's settings page, **Plugins**: switch on **Plugins** and **Community plugins**.
2. Install **Speaker ID**: from **Browse plugins** once the plugin index lists it, or from a file now: download
   `speaker-id-<version>.hmp` from [Releases](../../releases) and pick it with **Install from file**. The Echo shows
   what it may do ("Hears everything said to this Echo after the wake word or the button") and waits for its action
   button: press it once.
3. On the plugin's card, **Voice model**: click **ECAPA-TDNN 512 (fp16, 12.5 MB)** to fetch it, or upload
   [`models/ecapa512_fp16.spk`](models/ecapa512_fp16.spk). The card's row turns to "0 requests · …".
4. Talk to the Echo as always. The first person becomes `Voice 1` after three requests; the next one `Voice 2`.
   See which one lights up and write the names on the card.

The author's key, as the Echo shows it for this plugin: **`a71d 3d59 230a 6670`**. An Echo pins it at the first
install and takes updates only with it.

## In Home Assistant

| Entity | What it says |
|---|---|
| `binary_sensor.<echo>_plugin_<n>_speaker_id_voice_1` | **on**: the last judged request was Voice 1. It stays on until another voice, an unknown or a too short request comes |
| `binary_sensor.<echo>_plugin_<n>_speaker_id_voice_2` | the same for Voice 2 |
| `binary_sensor.<echo>_plugin_<n>_speaker_id_voice_3` | the same for Voice 3 |
| `sensor.<echo>_plugin_<n>_speaker_id_speaker` | the **name** of the last speaker (or `unknown`) as text — changes only when the speaker changes |
| `sensor.<echo>_plugin_<n>_speaker_id_statistics` | the card's statistics row. It changes after **every** judged request, so it is also the trigger for "each time someone speaks" |

| Action | |
|---|---|
| `esphome.<echo>_p<n>_speaker_id_enroll_1` (`_2`, `_3`) | **Enroll voice 1** (2, 3): register that slot — see [below](#recognition-mode-and-enrolling-voices) |
| `esphome.<echo>_p<n>_speaker_id_forget_1` (`_2`, `_3`) | **Forget voice 1** (2, 3): frees that place |
| `esphome.<echo>_p<n>_speaker_id_reset` | **Forget all voices**: all voices, the unknown ones and the counters |

`<echo>` is your Echo's name in Home Assistant (as in `media_player.<echo>`), `<n>` the number hassmic gave the plugin
on that Echo. The easiest way to the real ids: **Settings → Devices & services → Entities**, search `speaker_id`.
The same actions are the **Run** buttons on the card; each wants a second press within 10 s.

## The plugin's card

```
Voice 1          On
Voice 2          Off
Voice 3          Off
Statistics       148 requests · 137 known · 10 unknown · 1 too short | Anna 95 · Max 41 · Voice 3 free
                 | 2 unknown kept | last: Max, likeness 59, 2.6 s
Forget voice 1   [Run]
Forget voice 2   [Run]
Forget voice 3   [Run]
Forget all voices [Run]
```

- **known / unknown / too short**: how every request since the start (or the last "Forget all") was judged.
- **Anna 95**: the voice's name and how often it was heard; **free**: a place nobody holds.
- **unknown kept**: unknown requests waiting to become a new voice.
- **last**: the last request, its likeness with the voice it was given (or the nearest one), and how long the Echo
  worked on it.

## Recognition mode and enrolling voices

The **Recognition mode** setting has two values:

- **Automatic** (default) — learns voices by itself from ordinary requests, as above. No setup.
- **Enrolled** — recognizes *only* voices you register, and never learns from ordinary requests, so the TV, guests
  and anyone unenrolled always read as `unknown`. The mode to pick when you want just the people of the house
  recognized and nothing else.

**To enrol a voice** (works in either mode — an enrolled voice is never changed by ordinary requests):

1. Press **Enroll voice 1** (the `enroll_1` action, on the card or from Home Assistant). The statistics row shows
   `Enrolling Voice 1: 0/3`.
2. Talk to the Echo **three times** with ordinary complete requests ("Alexa, what's the weather?") — no special
   phrase. Each accepted one moves it to `1/3`, `2/3`, `3/3`.
3. On the third it checks the three sound like one person, are distinct from your other enrolled voices, and are
   clear enough, then saves: `Voice 1 enrolled (3/3)`.

Press **Enroll voice 1** again to cancel; it also cancels itself after **2 minutes**, on a restart, or if the model
changes. A muted, too-short, clipped, incomplete, or too-similar request is rejected with the reason on the card —
just try again. Nothing is saved until the third request succeeds, so a cancel or a failure leaves any previous
voice in that slot untouched. No audio is kept — only the voice print.

See [Recognition modes & enrolling](docs/TUNING.md#recognition-modes) for every rejection reason and the thresholds
that govern it.

## Automations

The idea in one line: **a voice sensor turns on when that person speaks**, and stays on until someone else does.
Home Assistant does the rest. The simplest example follows — written for an Echo called `my_echo` with the plugin as
number `1`; put in your own ids from the table above. **[More recipes in Tuning](docs/TUNING.md#automations)**: count
each person's requests, turn the volume down for a child, and the thresholds that tune it all.

### Greet a person when it is their turn

Fires when the speaker **changes** to Voice 1: two requests of Voice 1 in a row turn it on once.

```yaml
alias: "Speaker ID: greet Voice 1"
triggers:
  - trigger: state
    entity_id: binary_sensor.my_echo_plugin_1_speaker_id_voice_1
    from: "off"
    to: "on"
actions:
  - action: assist_satellite.announce
    target:
      entity_id: assist_satellite.my_echo_assist_satellite
    data:
      message: "Hello, Anna"
mode: single
```

> [!NOTE]
> The answer comes 1–3 s after the request ends, often while the reply already plays. Use it for what comes next,
> not to change the reply to that very request.

## Limits

- Voices are numbered in the order they are first heard; which one is whom you see when they light up.
- Three places. A guest who talks three times takes a free one: **Forget voice N** frees it again.
- Short commands under about 1.5 s of speech are less sure; under 1 s they are not judged.
- Each Echo learns its own voices: another Echo starts from nothing.
- Not a lock, not a proof (see the caution at the top).

## Privacy

- **What it hears**: each request said to this Echo after the wake word or the button, as a copy. Nothing between
  requests, nothing while the microphones are off.
- **What it keeps**: up to 8 voice prints per voice and 8 unknown ones (192 numbers each, int8) and the counters:
  at most 6.4 kB on the Echo, written at most once a minute. No audio, no words.
- **What it sends**: the three sensors and the statistics row to Home Assistant, through hassmic. It has no network
  of its own (no `net.*` capability).
- **Its log**: one line per request with the seconds of speech and the likeness with each voice, numbers only.

## Licence

Apache License 2.0 ([`LICENSE`](LICENSE)). The voice model is converted from
[WeSpeaker's ECAPA-TDNN 512](https://huggingface.co/Wespeaker/wespeaker-voxceleb-ecapa-tdnn512), trained on
[VoxCeleb](https://www.robots.ox.ac.uk/~vgg/data/voxceleb/), Apache License 2.0. `sdk/hmplugin.c` is hassmic's (MIT).
The tests use [LibriSpeech](https://www.openslr.org/12) (CC BY 4.0).

---

*Built with Claude and Codex. A fork of [bebo-creator/hassmic-plugin-speaker-id](https://github.com/bebo-creator/hassmic-plugin-speaker-id),
modified — Apache-2.0. Not affiliated with, or endorsed by, Amazon, or the hassmic / echo-dot-assist project.*
