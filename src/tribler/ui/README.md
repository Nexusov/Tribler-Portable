# Tribler web UI

## Getting started

Use Node.js 22.12 or later in the 22.x series to match the portable builds. Build the web UI or serve it from the Vite development server.

Building the web UI works as follows:

```
cd src/tribler/ui/
npm ci --ignore-scripts
node --experimental-strip-types --test tests/*.test.mjs
npm run build
```

This will create a `dist` folder which will automatically be served after Tribler restarts.

Alternatively, while working on the web UI, it's often more convenient use the development server:

```
cd src/tribler/ui/
rm dist -r
npm ci --ignore-scripts
npm run dev
```

After restarting Tribler, requests to `/ui` will be forwarded to the development server. Tribler assumes that the development server will run at `http://localhost:5173`.

## Check video playback

Use Chrome with developer mode enabled in Tribler and a completed download containing two MP4 files.

1. Right-click the download and choose **Stream**. Check playback, pause and seeking.
2. With [FFmpeg installed](../../../build/portable/README.md), choose **Play with FFmpeg** and wait for playback to start.
3. Switch files during playback. Confirm that the previous transcode request stops and the new file plays directly.
4. Start FFmpeg again and close the dialog before the video ends. Verify that the FFmpeg process exits and another stream can start immediately.
