# Security

Run this server only through a trusted local MCP client over stdio. It is not a
multi-user gateway and should not be deployed as an unauthenticated public HTTP
service. Use your own Google API key and a dedicated output directory.

- Never paste keys, signed URLs, private media, or account identifiers into issues.
- The server intentionally accepts inline image bytes, not remote URLs or file paths.
- The generation tool requires an explicit cost acknowledgement; MCP clients
  should also display their own approval UI before billable calls.
- Review Google API terms, data processing, and charges before sending inputs.

If you discover a suspected security issue, use GitHub's private vulnerability
reporting feature if available. Otherwise open a minimal issue asking for a
private reporting channel without disclosing sensitive details.

This early release has offline tests, not a formal security certification;
live API compatibility and additional deployment environments need community
testing.
