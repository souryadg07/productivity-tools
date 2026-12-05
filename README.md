# Productivity Tools

Small tools I built for myself to speed up studying and everyday tasks. Each folder is a self-contained project with its own README.

| Tool | What it does | Stack |
|---|---|---|
| [nptel-slide-extractor](nptel-slide-extractor/) | Turns an NPTEL transcript PDF into a PDF of just the slides | Python |
| [youtube-screenshot-tool](youtube-screenshot-tool/) | Captures frames from a video while you watch, on demand or every N seconds, and saves them as PNGs | HTML, JavaScript |
| [flight-price-tracker](flight-price-tracker/) | Tracks flight prices, forecasts them with Prophet, and sends an SMS through Twilio when a price moves unusually | Python |
| [lecture-capture-mcp](lecture-capture-mcp/) | MCP server for Claude Code that records a lecture playing in the browser (system audio to a local Whisper transcript, plus de-duplicated screenshots); its skill turns the capture into study notes | Python, MCP |
| [skills](skills/) | Claude Code skills, such as keeping my GitHub, CV, resume and LinkedIn in step when a project changes | Markdown |

Credentials are read from environment variables; see each tool's `.env.example` where one is needed.
