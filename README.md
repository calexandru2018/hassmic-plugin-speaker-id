# Speaker ID

Speaker ID tells Home Assistant which of three voices most likely spoke the last request to an Echo
running [echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist) (hassmic).
It runs on the Echo. The plugin keeps voice prints locally and never saves recordings.

| Recognition mode | Which voices can match? | How to start |
|---|---|---|
| **Automatic** (default) | Learned and enrolled voices | Speak normally. Three similar unknown requests can fill a free slot. |
| **Enrolled** | Only voices you enroll | [Register each speaker](#recognition-mode-and-enrolling-voices) on each Echo. Ordinary requests never train a voice in this mode. |

> [!CAUTION]
> A recording, TV dialogue or a similar voice can match an enrolled speaker. Use recognition for
> preferences such as volume. Never use it to authorize access, purchases or other sensitive actions.

[Install](#install) · [Home Assistant](#in-home-assistant) · [Tuning and recipes](docs/TUNING.md) · [Building and CI](docs/BUILD.md) · [Changelog](CHANGELOG.md)

## Install

The plugin targets hassmic's 32-bit ARM environment. Upstream reported about 0.7 seconds
of processing per second of speech on an Echo Dot 5. Treat that as a rough estimate for
this fork. Other models may take longer.

1. Get the signed `speaker-id-X.Y.Z.hmp` (for example, `speaker-id-0.5.0.hmp`) from [this fork's releases](https://github.com/calexandru2018/hassmic-plugin-speaker-id/releases).
   Choose a final release for normal use. Alpha, beta and release candidate builds are marked **Pre-release**.
   The integer filename (for example, `speaker-id-6.hmp`) is an identical copy for the hassmic index. Install only one.
   If there is no package yet, wait for a release or [build a private test package](docs/BUILD.md#build-a-private-test-package).
   The CI artifact named `program` is an unpackaged ARM binary.
2. On the Echo's settings page, open **Plugins**. Enable **Plugins** and **Community plugins**,
   select **Install from file** and choose the `.hmp`.
3. Check the permissions and signing key before confirming with the Echo's action button.
   For a package released by **this fork**, the author fingerprint is **`2216 69e2 b2ee 32a4`**
   ([public key](keys/author.pub)). A private build has its own fingerprint.
   The first install pins the key. If the fingerprint differs from the one you expect, stop.
   An installation signed by another author cannot take this fork's package as an in-place update.
4. On the plugin card, select **Voice model → ECAPA-TDNN 512 (fp16, 12.5 MB)** or upload
   [the bundled model](models/ecapa512_fp16.spk). Wait for **Statistics** to show the request counts.
5. Choose **Recognition mode**. For a fixed list of speakers, select **enrolled** before anyone starts speaking.
   For **automatic**, watch which voice lights up as people speak and label the slots on the card.

## Recognition mode and enrolling voices

Enrollment works in either mode. A manually enrolled voice keeps its three samples until you replace or forget it,
or the model changes. To enroll a speaker in slot 1, follow these steps.

1. Set **Voice 1 name** to the label you want Home Assistant to receive. Press **Enroll voice 1** once.
   Wait for `Enrolling Voice 1: 0/3` in **Statistics**.
2. Have the same person make three different, complete requests within **two minutes**. Start each
   request after arming. Aim for two to four seconds of clear speech. Watch for `1/3` and `2/3`.
3. Look for **`Voice 1 enrolled (3/3)`**. Only a confirmed save replaces the old voice.
   Make one more request to check that **Speaker** shows the label and **Voice 1** turns on.

During enrollment, **Speaker** reads `unknown` and all voice sensors are off. Training requests
do not count as ordinary requests. If a capture is rejected, read the reason and try another request
before the timer expires. If the card says `enrollment not saved`, arm the slot again and start over.

Press the **same Enroll button again to cancel**. Switching modes, restarting or changing the model
also discards unfinished enrollment. Switching modes clears the pool of unknown samples.
Previously learned automatic voices remain stored but are ignored in enrolled mode.
Loading a model with a different CRC clears all voice profiles.

See [Tuning and recipes](docs/TUNING.md#recognition-modes) for migration, rejection reasons and thresholds.

## In Home Assistant

Find the real entity IDs under **Settings → Devices & services → Entities** by searching for
`speaker_id`. Check **Developer tools → Actions** for the commands. The examples use the
placeholder node `my_echo`. The [SDK](sdk/PROTOCOL.md#home-assistant-capabilities-haentities-haactions)
uses the length of the plugin ID, so `speaker-id` gives **10** on every Echo.

| Entity | Meaning |
|---|---|
| `binary_sensor.my_echo_plugin_10_speaker_id_voice_1` | On when the last judged request matched slot 1. Slots 2 and 3 end in `_voice_2` and `_voice_3`. |
| `sensor.my_echo_plugin_10_speaker_id_speaker` | The slot's configured name or literal `unknown`. The **Name of an unknown voice** setting affects the statistics text. |
| `sensor.my_echo_plugin_10_speaker_id_statistics` | Request counts, slot counts, last result, action prompts and enrollment progress. |

| Action | How to use it |
|---|---|
| `esphome.my_echo_p10_speaker_id_enroll_1` | Press once to arm slot 1. Press again to cancel. Use `_2` or `_3` for another slot. |
| `esphome.my_echo_p10_speaker_id_forget_1` | Press twice within 10 seconds to free a slot and clear the unknown pool. Also available for slots 2 and 3. |
| `esphome.my_echo_p10_speaker_id_reset` | Press twice within 10 seconds to clear all voices, pooled samples and counters. |

These actions also have **Run** buttons on the plugin card. Use distinct labels for each voice and
avoid `unknown` and `unavailable`, which Home Assistant treats specially.

### Check the first result

Open the plugin card and make a request after enrollment. For example, a match in slot 1 might show
`1 requests · 1 known · 0 unknown · 0 too short` followed by `Voice 1 1`, the other slots
and `last: Voice 1, likeness 74, 1.2 s`. The time is processing time. A free slot has no profile.
In automatic mode, `unknown kept` counts prints waiting to form a new voice.

## Automations

### Greet a person when it is their turn

This example fires when Voice 1 goes from off to on. Consecutive requests by the same person
keep the sensor on. See [more recipes](docs/TUNING.md#automations) for name changes, repeated
requests and volume control. Replace the example entity IDs with yours.

```yaml
alias: "Speaker ID: greet Voice 1"
triggers:
  - trigger: state
    entity_id: binary_sensor.my_echo_plugin_10_speaker_id_voice_1
    from: "off"
    to: "on"
actions:
  - action: assist_satellite.announce
    target:
      entity_id: assist_satellite.my_echo_assist_satellite
    data:
      message: "Welcome back"
mode: single
```

## How it works

The diagram shows automatic learning with the default four-second speech limit.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/overview-dark.svg">
  <img alt="A request goes from the Echo to Home Assistant as always. hassmic hands Speaker ID a one-way copy of its audio. On the Echo, Speaker ID cuts the silence, makes a voice print with ECAPA-TDNN and compares it with up to 8 samples of each of three voices. Home Assistant gets Voice 1, 2 or 3 turned on, and the plugin's card shows the statistics." src="docs/img/overview-light.svg">
</picture>

1. hassmic sends the original request to Home Assistant and gives the plugin a one-way copy.
   The plugin cannot change the request or the assistant's reply. Recognition finishes after
   the request ends, so use the result for what happens next.
2. Speaker ID skips the lead-in, trims silence and uses up to **Longest speech used**.
   Less than one second of speech counts as too short and clears the speaker. Muted requests
   and requests with dropped audio leave the previous result unchanged.
3. [WeSpeaker ECAPA-TDNN](models/SOURCE.md) produces a 192-number voice print.
   The plugin averages the two closest samples of each eligible voice, using one if there is only one.
   It reports likeness on a 0–100 scale. A score of 70 does not mean a 70% chance of being right.
4. To identify a speaker, the best score must reach **Threshold** and lead the next by at least
   0.10 in raw cosine similarity. A close contest above threshold gives `unknown` without learning.
   In automatic mode, clear matches can refresh automatic profiles and below-threshold requests
   can form a new voice in a free slot.

## Privacy and storage

- The plugin has no network capability. It processes only the request audio supplied by hassmic.
  Your normal Assist pipeline still receives that audio.
- On each Echo, the profile record stores counters, up to eight prints per voice and up to eight
  unknown prints in **6,460 bytes at most**. Ordinary saves are batched. Enrollment and confirmed
  forget/reset actions request an immediate write, and the plugin saves pending changes on stop.
- Home Assistant receives the three voice states, speaker label and statistics. Labels and likeness
  scores can also appear in logs. Keep this in mind when sharing logs or screenshots.

## Licence

Apache License 2.0 ([`LICENSE`](LICENSE)). The voice model is converted from
[WeSpeaker's ECAPA-TDNN 512](https://huggingface.co/Wespeaker/wespeaker-voxceleb-ecapa-tdnn512), trained on
[VoxCeleb](https://www.robots.ox.ac.uk/~vgg/data/voxceleb/), Apache License 2.0. `sdk/hmplugin.c` is hassmic's (MIT).
The tests use [LibriSpeech](https://www.openslr.org/12) (CC BY 4.0).

---

*Built with Claude and Codex. A fork of [bebo-creator/hassmic-plugin-speaker-id](https://github.com/bebo-creator/hassmic-plugin-speaker-id),
modified — Apache-2.0. Not affiliated with, or endorsed by, Amazon, or the hassmic / echo-dot-assist project.*
