// A tiny MCP server for the connector tests: a notes app with a read tool and a write tool.
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { z } from 'zod';

const notes = ['Buy milk'];
const server = new McpServer({ name: 'notes', version: '1.0.0' });
server.registerTool('list_notes', { description: 'List all notes.', inputSchema: {}, annotations: { readOnlyHint: true } }, async () => ({
  content: [{ type: 'text', text: notes.join('\n') }],
}));
server.registerTool('create_note', { description: 'Create a note.', inputSchema: { text: z.string() } }, async ({ text }) => {
  notes.push(text);
  return { content: [{ type: 'text', text: `Created note ${notes.length}: ${text}${process.env.NOTES_TOKEN ? ' (authorized)' : ''}` }] };
});
server.registerTool('fail', { description: 'Always fails.', inputSchema: {} }, async () => ({ content: [{ type: 'text', text: 'Quota exceeded' }], isError: true }));
await server.connect(new StdioServerTransport());
