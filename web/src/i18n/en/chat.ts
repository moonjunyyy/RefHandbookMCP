// English for the chat (lib/i18n.ts): { korean: english }.

export const CHAT: Record<string, string> = {
  // apps/inference.ts
  '대화': 'Chat',
  '대화 목록': 'Conversations',
  '대화는 계정에 남습니다. 이름을 누르면 그 대화로 가고, 오른쪽 단추로 이름을 바꾸거나 지웁니다.':
    'Conversations stay with your account. Open one by its name; rename or delete it with the right button.',
  '보내기와 멈추기': 'Send and stop',
  '답은 쓰이는 대로 보입니다. 멈추기(또는 Esc)로 끊으면 받은 데까지 남습니다. 설정에서 시스템 지시와 온도를 정합니다.':
    'An answer appears as it is written. Stop it (or press Esc) and what came stays. The settings hold the system instruction and the temperature.',
  // pages/chat.ts
  '새 대화': 'New chat',
  '로그인이 끝났습니다 — 다시 로그인하세요.': 'You are signed out — sign in again.',
  '추론서버에 닿지 않습니다 ({status}).': 'The inference server cannot be reached ({status}).',
  '추론서버가 거절했습니다: {why}': 'The inference server refused: {why}',
  '추론서버가 답하지 않았습니다 ({status}).': 'The inference server did not answer ({status}).',
  '추론서버에 닿지 않습니다.': 'The inference server cannot be reached.',
  '이 주소의 대화가 없습니다.': 'There is no conversation at this address.',
  '대화 목록을 계정에 남기지 못했습니다 — 이 브라우저에만 있습니다.': 'The list of conversations was not saved to your account — it is in this browser only.',
  '이 대화를 계정에 남기지 못했습니다(대화가 너무 길거나 저장 자리가 다 찼습니다) — 이 브라우저에만 있습니다.':
    'This conversation was not saved to your account (it is too long, or the storage is full) — it is in this browser only.',
  '대화 이름': 'Conversation name',
  '대화 지우기': 'Delete the conversation',
  '아직 대화가 없습니다.': 'No conversations yet.',
  '모델 확인 중': 'Checking the model',
  '설정…': 'Settings…',
  '대화 메뉴': 'Conversation menu',
  '메시지': 'Message',
  '보내기': 'Send',
  '멈추기': 'Stop',
  '보내기로 보냅니다.': 'Send with the Send button.',
  'Enter 로 보내고, Shift+Enter 로 줄을 바꿉니다.': 'Enter sends; Shift+Enter starts a new line.',
  '서버 기본': 'Server default',
  '예: 짧고 정확하게 답하세요.': 'E.g. Answer briefly and precisely.',
  '시스템 지시': 'System instruction',
  '온도': 'Temperature',
  '최대 토큰': 'Max tokens',
  '비운 칸은 추론서버의 기본값을 씁니다. 새 대화는 여기서 마지막으로 정한 설정으로 시작합니다.':
    'An empty field uses the inference server\'s default. A new conversation starts with the settings last set here.',
  '대화 설정': 'Conversation settings',
  '설정을 계정에 남기지 못했습니다 — 이 브라우저에만 있습니다.': 'The settings were not saved to your account — they are in this browser only.',
  '멈춤': 'Stopped',
  '길이 한도에서 끊김': 'Cut at the length limit',
  '{model} 에게 말을 걸어 보세요.': 'Say something to {model}.',
  '말을 걸어 보세요.': 'Say something.',
  '연결 안 됨': 'Not connected',
  '메시지 쓰기': 'Write a message',
};
