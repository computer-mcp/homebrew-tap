cask "computer-mcp" do
  version "0.1.1"
  sha256 "d767af17baf8d52be5ffe784e49e74747fb302a2fe7a464ccbb8ca93a8a7e825"

  url "https://github.com/computer-mcp/computer-mcp/releases/download/v#{version}/Computer-MCP-#{version}-universal.dmg"
  name "Computer MCP"
  desc "Governed local MCP gateway for ChatGPT"
  homepage "https://github.com/computer-mcp/computer-mcp"

  depends_on macos: :sonoma

  app "Computer MCP.app"
end
