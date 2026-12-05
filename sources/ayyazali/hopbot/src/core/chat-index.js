// What the sidebar needs to know about a chat, without its full history.

/** A one-line preview: the latest text in the conversation. */
export function chatPreview(messages = []) {
  for (let i = messages.length - 1; i >= 0; i--) {
    const { role, content } = messages[i];
    if (role === 'system') continue; // profile and date notes aren't conversation
    const blocks = typeof content === 'string' ? [{ type: 'text', text: content }] : content ?? [];
    for (let j = blocks.length - 1; j >= 0; j--) {
      const block = blocks[j];
      if (block.type === 'text' && block.text?.trim()) {
        return block.text.replace(/[#*_`>|]/g, '').replace(/\s+/g, ' ').trim().slice(0, 140);
      }
    }
  }
  return '';
}

export function chatSummary(chat) {
  return {
    id: chat.id,
    agentId: chat.agentId,
    title: chat.title,
    updatedAt: chat.updatedAt,
    computerUse: chat.computerUse,
    unread: Boolean(chat.unread),
    preview: chatPreview(chat.messages),
  };
}
