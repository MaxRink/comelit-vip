# Video settings

Version 0.3.7, 2026-12-01. Describes the integration as of 0.3.6.

What the three video options do on a Comelit 6741W monitor in Kit mode, as
measured on one on 2026-11-29. Each row is one live view at night, sound off,
recorded for 12 s. Other panels may differ; the diagnostics show what yours
sends, under `calls_of_our_own.recent[-1].video`.

## What was measured

| Asked for: size / frame rate / rate | Came | Pictures a second | kbit/s | Sequence gaps | Held back after loss | First picture |
|---|---|---|---|---|---|---|
| 320x240 / 16 / 0 (the default) | 320x240 | 15.7 | 226 | 0 | 0.0 s | 2.4 s |
| 640x240 / 16 / 1000 | 640x240, one field | 15.5 | 1080 | 3 | 0.6 s | 2.8 s |
| 640x480 / 16 / 1000 | 640x240, one field | 15.5 | 1078 | 2 | 0.7 s | 2.9 s |
| 800x480 / 16 / 1000 | 640x240, one field | 15.5 | 1077 | 2 | 0.7 s | 2.8 s |
| 640x240 / 5 / 1000 | 640x240, one field | 12.3 | 1317 | 12 | 5.6 s | 3.1 s |
| 640x240 / 30 / 1000 | 640x240, one field | 15.5 | 1092 | 2 | 0.7 s | 2.9 s |
| 640x240 / 16 / 0 | 640x240, one field | 15.6 | 361 | 2 | 0.6 s | 2.9 s |
| 640x240 / 16 / 512 | 640x240, one field | 15.6 | 510 | 2 | 0.6 s | 3.0 s |
| 640x240 / 16 / 1024 | 640x240, one field | 15.5 | 1111 | 4 | 0.7 s | 2.9 s |

"First picture" is from the switch-on to the first key frame at Home
Assistant. No recorded clip had a freeze of half a second or more.

## Picture size to ask for

The panel has two pictures and no others:

- **320x240**, a whole picture.
- **640x240**, one field of an interlaced picture: twice as wide, the same
  number of lines. Any larger size, 640x480 or 800x480, gives exactly this.

Both show the same view. Scaled to 4:3 they match (SSIM 0.90), and zooming
one against the other makes the match worse. What looks like another
perspective is 640x240 shown as it is sent, 8:3. Show it at 4:3. On the
WebRTC Camera card:

```yaml
style: "video {aspect-ratio: 4/3; object-fit: fill}"
```

| 320x240 | 640x240, shown at 4:3 |
|---|---|
| ![320x240](images/video-320x240.jpg) | ![640x240 at 4:3](images/video-640x240.jpg) |

640x240 as it is sent:

![640x240 as sent](images/video-640x240-as-sent.jpg)

640x240 costs about five times the rate, comes 0.3 to 0.5 s later, and had
two to four sequence gaps a call where 320x240 had none. After a gap the
picture stands still until the next key frame, here 0.2 to 0.35 s each time.

## Frame rate to ask for

The panel sends about 15.5 pictures a second and no more: 16 and 30 give the
same. It does not honour 5: it sent 12.3 a second, at a higher rate, with
six times the loss. Leave it at 16. Values between 5 and 16 are untested, and so are those
below 5, which the form takes from 0.3.7.

## Rate field of the video request

Honoured at 640x240: 0 gives the panel's own low rate, about 360 kbit/s; 512
gives 510; 1000 and 1024 give about 1100. **auto** sends 0 for 320x240 and
1000 for a larger picture, as the Comelit app does. At night the noise of the
sensor takes most of the rate, and 512 looks close to 1000 in a still. By day
it was not compared.

## Ask for a key frame every ... seconds

A viewer can only start at a key frame. The panel sends one every 64
pictures, about four seconds. It also sends one about half a second after a
video request that is sent again: in the recordings above the request
repeated 15 s into the call is followed by a key frame, out of step with the
others, in four clips of nine (the other five end before it); and after each sequence gap, where the request
is sent again, the picture was back within 0.2 to 0.35 s, not after the two
seconds a wait for the next regular key frame takes on average.

The integration sends the request again when a viewer joins the relay and
after a loss. A browser that joins go2rtc after go2rtc has joined the relay
is not seen here, and waits for the next regular key frame; so does a browser
that lost a packet on its own connection. With this option at 1 or 2 a key
frame is asked for all the time, and such a wait is at most that long plus
half a second. A key frame at 640x240 is 13 to 17 kB, a picture between is
8 kB on average, so the rate rises by about a twentieth at 1 s.

0, the default, asks for none. Asking every second or two through a whole
call is untested on a panel.

## Where the first seconds go

For a live view of 2026-11-29 with sound, in seconds from the switch-on:

| | |
|---|---|
| 0.0 | switch on |
| 0.7 | the panel answers the call |
| 1.2 | the call is set up, the video request is out |
| 3.0 | the first video packet, a key frame |
| 5.6 | the first sound |

Our part is the first 1.2 s, of which the panel's answers take most. The
1.8 s to the first picture and the 4.4 s to the first sound are the panel
starting its camera and its microphone: the sound came 5.5 s after the setup
before 0.3.3 asked for it again, and 5.6 s with three more requests, so asking
does not help. Since 0.3.5 each entry of `calls_of_our_own.recent` has
`answer_ms`, `video_request_ms`, `first_video_packet_ms`, `first_video_ms`,
`voice_request_ms` and `first_audio_ms`, which tell the two apart for your
panel.

The browser adds its own: in a Firefox profile of the same evening the
WebRTC Camera card needed 1.9 s from its start to the first decoded picture,
with six `icecandidateerror` events before it. That is the card and go2rtc,
not this integration. Things to try there: a `candidates` list in go2rtc's
`webrtc` section that names the address of Home Assistant on the LAN, so that
no candidate has to fail first; and `mode: webrtc,mse` on the card, since MSE
needs no ICE.
