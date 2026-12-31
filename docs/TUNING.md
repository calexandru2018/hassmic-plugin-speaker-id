# Tuning and recipes

Start with [installation and enrollment](../README.md#install). Change one setting at a time,
then test with several different requests from each speaker at their usual speaking distance.

## Recognition modes

Use **automatic** if you want the Echo to discover up to three voices. Use **enrolled** if
you want to choose which voices can match. A guest or TV can take a free slot in automatic
mode. In enrolled mode neither can create a profile, though similar speech or a replay can
still match an existing one.

Each Echo has its own profiles. Switching modes discards unfinished enrollment and clears the
pool of unknown prints. Automatic profiles stay on disk and start matching again when you
return to automatic. Manually enrolled prints stay frozen in either mode.

**Upgrading an existing profile store.** V4 reads V1, V2 and V3 profiles as automatic.
Giving a slot a name does not enroll it. If you switch to enrolled mode after upgrading,
expect `unknown` until you register a voice. A model with a different CRC invalidates all
stored profiles. Enroll again after changing models.

### Enrolling voices

Press **Enroll voice N** once, then make three different requests within two minutes.
The timer starts when you arm the slot. Only requests begun after arming qualify.
Wait for the card to show `1/3`, then `2/3`, then `Voice N enrolled (3/3)`.
The speaker stays `unknown` during training. Test with a fourth request.

A rejected sample leaves earlier accepted samples in place. If someone else spoke first,
press the same button to cancel, then press it once more to start over. Arming a different
slot discards the previous attempt. On timeout, restart or a failed write, the prior saved
voice stays in place. The normal model-change rule above still applies.

| Message on the card | What to try |
|---|---|
| `too short` / `speech exceeds length limit` | Speak for at least one second and stay under **Longest speech used**. Try a two- or three-second request. |
| `muted` / `incomplete request` / `missing audio` | Unmute if needed and let the next request finish without cancelling or interrupting. |
| `clipped audio` | Move a little farther away, speak at a normal level and keep the request brief. |
| `inconsistent voice` | Check that the same person is speaking and reduce background speech. |
| `duplicate request` | Use a different utterance. Repeated request IDs and nearly identical prints are rejected. |
| `matches another enrolled voice` / `ambiguous voice` | Check which slot already holds this voice. Re-enroll that slot to replace its samples. |
| `below enrollment threshold` | Try clearer speech. If you raised either threshold, try the defaults. |
| `enrollment not saved` | Check the plugin log for storage errors, wait for the Echo to accept writes and start a fresh enrollment. |

Each pair of samples must reach a cosine similarity of 0.45. A pair at or above 0.9999
counts as a duplicate. At the final check, each sample's mean similarity to the other two
must reach **both** configured thresholds after rounding. It must also lead the closest other
enrolled voice by at least 0.10 before rounding. A sample matching another enrolled slot at
**Threshold** is rejected even if the captures agree with each other.

## Thresholds

| Setting | Default | Effect |
|---|---|---|
| **Threshold** | 50 | Minimum rounded likeness to name a voice. Raising it usually trades fewer wrong names for more unknowns. |
| **Learns above** | 60 | Minimum rounded likeness to update an automatic profile after a clear match. Also applies to final enrollment validation. |
| **Longest speech used** | 4 s | Ordinary recognition uses up to this much trimmed speech. Enrollment rejects longer speech. Adjustable from 2 to 10 seconds. |
| Minimum lead | 0.10, fixed | Raw cosine gap between the best and second-best voices. A smaller gap makes an otherwise qualifying request ambiguous. |

Keep **Learns above** at or above **Threshold**. If people are confused with one another,
try raising **Threshold** by five points and test again. If clear speech frequently gives
`unknown`, compare the reported likeness with **Threshold** before lowering it. A small
lead over a second voice can still prevent a match.

In automatic mode a below-threshold print can enter the pool. When three prints cluster,
the plugin compares their normalized center against known voices. A cluster that already
matches one is dropped. A free slot is required for a new voice.

## Automations

Replace the example IDs with your [actual entities](../README.md#in-home-assistant).
The prefix `plugin_10` comes from the ten characters in `speaker-id`. All actions
run after recognition, which can finish while Assist is already replying.

### Greet by name with the speaker sensor

This uses a [state trigger](https://www.home-assistant.io/triggers/state/) and
[Assist satellite announcements](https://www.home-assistant.io/integrations/assist_satellite/).
The greeting fires when the label changes to a known name. Two consecutive requests
with the same label leave the state unchanged. Renaming a slot can also change the label.

```yaml
alias: "Speaker ID: greet by name"
triggers:
  - trigger: state
    entity_id: sensor.my_echo_plugin_10_speaker_id_speaker
    to: null
conditions:
  - condition: template
    value_template: >-
      {{ trigger.from_state is not none and trigger.to_state is not none
         and trigger.from_state.state != 'unavailable'
         and trigger.to_state.state not in ['unknown', 'unavailable', ''] }}
actions:
  - action: assist_satellite.announce
    target:
      entity_id: assist_satellite.my_echo_assist_satellite
    data:
      message: "Hi {{ trigger.to_state.state }}"
mode: single
```

### Count repeated requests from the same speaker

Create a [counter helper](https://www.home-assistant.io/integrations/counter/) named
`counter.requests_voice_1`. The plugin publishes **Statistics** before the separate voice
sensors. Use the same statistics update for the count and the label to avoid reading the
previous speaker. The example uses the default label `Voice 1`. Change it if you renamed
that slot. Duplicate this automation for other labels and counters.

The check requires both the total and known counts to increase by one. It ignores button
prompts, enrollment, unknowns, short requests and resets. It skips updates if Home Assistant
missed an intermediate state or the 255-byte text limit cut off the last speaker. Treat
this as a convenience counter.

```yaml
alias: "Speaker ID: count Voice 1 requests"
triggers:
  - trigger: state
    entity_id: sensor.my_echo_plugin_10_speaker_id_statistics
    to: null
conditions:
  - condition: template
    value_template: >-
      {% set old = trigger.from_state.state if trigger.from_state is not none else '' %}
      {% set new = trigger.to_state.state if trigger.to_state is not none else '' %}
      {% set before = old.split() %}
      {% set after = new.split() %}
      {{ before | length >= 5 and after | length >= 5
         and before[1:3] == ['requests', '·'] and after[1:3] == ['requests', '·']
         and before[4] == 'known' and after[4] == 'known'
         and (after[0] | int) == (before[0] | int) + 1
         and (after[3] | int) == (before[3] | int) + 1
         and ' | last: Voice 1, likeness ' in new }}
actions:
  - action: counter.increment
    target:
      entity_id: counter.requests_voice_1
mode: queued
```

### Use a quieter volume for Voice 2

This example uses 40% while Voice 2 is on and 70% when it turns off, including after an
unknown or too-short result. It sets fixed levels, so choose values appropriate for the device.

```yaml
alias: "Speaker ID: quieter for Voice 2"
triggers:
  - trigger: state
    entity_id: binary_sensor.my_echo_plugin_10_speaker_id_voice_2
    from:
      - "on"
      - "off"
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
