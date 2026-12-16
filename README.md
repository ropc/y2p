# y2p

youtube2podcast

extracts the audio from a youtube video and outputs a podcast to `$OUTPUT_DIR`,
including .rss feed and audio file in `$OUTPUT_DIR/audio/`. these files can then
be hosted on an HTTP server reacheable at `$EXTERNAL_URL`

## configuration

`.env` file with the following:
```
METADATA_PATH="./metadata.json"
OUTPUT_DIR="./output/"
EXTERNAL_URL="https://example.com/"
```

## usage

```
uv run y2p https://youtube.com/eXaMPLe
```
