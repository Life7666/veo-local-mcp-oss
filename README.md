# Veo Local MCP

A small, independent, local-first Model Context Protocol server for the public Google Gemini Veo video API. It lets a compatible MCP client start a video generation, check its status, and download the result to a directory on the same machine.

This is an early open-source release, not an official Google or OpenAI product. The video API may be billable and model availability may vary by account. The included tests use mocked HTTP responses; they do not spend video-generation credits.

## Features

- Prompt-to-video and up to three inline PNG, JPEG, or WebP reference images.
- Three tools: `generate_video`, `check_video_status`, `get_video`.
- Standard stdio MCP transport: there is no HTTP listener, public endpoint, or shared hosted account.
- Explicit `confirm_cost=true` required to start a generation.
- Reference images are passed as inline base64 only; arbitrary URLs and local file paths are not accepted.
- API credentials are read from the local environment. Download redirects are narrowly validated; the API key is never forwarded to a different origin.
- Completed MP4s are written into an operator-selected local output directory with unique filenames.

## Install

Python 3.12 recommended. Create a virtual environment, then install the pinned dependencies:

```sh
python -m venv .venv
# Linux/macOS:
. .venv/bin/activate
# Windows PowerShell (instead of the line above):
# .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Set `GEMINI_API_KEY` in your shell or in the MCP client's secret/environment configuration. Set `VEO_OUTPUT_DIR` to a dedicated local output folder, if desired. Never commit an actual key.

Configure your MCP client to start the virtual environment's Python executable with the absolute path to `server.py`. For example, a typical MCP JSON configuration:

```json
{
  "mcpServers": {
    "veo-local": {
      "command": "/absolute/path/to/.venv/bin/python",
      "args": ["/absolute/path/to/veo-local-mcp/server.py"]
    }
  }
}
```

Adjust this example to your host and operating system. Ensure the client explicitly passes GEMINI_API_KEY from its own secrets/environment configuration to the child process. The server uses stdio and is not intended to be exposed to the public internet.

## Usage

1. Confirm with the user that one Veo generation may incur Google API charges.
2. Call `generate_video` with the prompt and approved generation settings; set `confirm_cost` to true only after that approval.
3. Poll `check_video_status` using the returned operation name, without starting another generation.
4. When complete, call `get_video` to write the MP4 locally.

For the current Veo API options, refer to [Google's video generation documentation](https://ai.google.dev/gemini-api/docs/video). For MCP host integrations, see the [MCP Python SDK docs](https://py.sdk.modelcontextprotocol.io/).

## Tests

```sh
python -m unittest discover -s tests -v
```

The suite checks request validation, explicit cost acknowledgment, bounded inline reference handling, operation identifier validation, credential isolation during downloads, and the generate/status/download workflow using mocked HTTP. No live generation is required.

## Security and contributions

This project is deliberately scoped to local, trusted MCP clients. See [SECURITY.md](SECURITY.md). Contributions, compatibility reports, documentation improvements, and additional test cases are welcome.

## License

MIT. See [LICENSE](LICENSE).
