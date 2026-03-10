export const FAQ_ITEMS = [
  {
    question: 'What happens if I pay but do not use the preimage?',
    answer:
      'You can use a paid preimage once by re-sending your request with L402 authorization.',
  },
  {
    question: 'How are variable-cost L402 requests priced?',
    answer:
      'They use a conservative estimate based on the current input plus requested max tokens, or the model default output cap if you omit it. The L402 path settles once against that estimate.',
  },
  {
    question: 'Do you support prepaid balance?',
    answer:
      'Yes. Use POST /api/v1/topup, pay invoice, then POST /api/v1/topup/claim to get a Bearer token with balance_sats.',
  },
  {
    question: "What's the preimage?",
    answer: 'Cryptographic proof of payment. Verify sha256(preimage) == payment_hash.',
  },
  {
    question: 'Can I use this from any country?',
    answer: 'If you can send a Lightning payment, yes.',
  },
  {
    question: 'Is this affiliated with OpenAI?',
    answer: 'No. This is an independent proxy service.',
  },
  {
    question: 'What if OpenAI is down?',
    answer: 'You receive an upstream error response. For prepaid token requests, the estimated debit is refunded when upstream returns an error.',
  },
  {
    question: 'Why not use OpenAI directly?',
    answer: 'You can, if you have access and are in a supported region.',
  },
  {
    question: 'Do you store my prompts?',
    answer: 'Prompts are proxied to upstream providers. The gateway does not require persistent request-body storage for prepaid or L402 flows.',
  },
  {
    question: 'Is there a rate limit?',
    answer: 'Upstream rate limits apply and are passed through.',
  },
  {
    question: 'How does Task Marketplace escrow work?',
    answer:
      'When a buyer accepts a quote, the task budget is locked in escrow. The contractor delivers work, and the buyer confirms to release payment. If there\'s a dispute, funds stay in escrow until resolved.',
  },
  {
    question: 'Are quote messages private?',
    answer:
      'Yes. Each quote has its own message thread visible only to the task buyer and that quote\'s contractor. Other bidders cannot see your conversation.',
  },
  {
    question: 'Can I negotiate the price on a quote?',
    answer:
      'Yes. Contractors can update their quote price and description while the quote is still pending. Use the message thread to discuss terms before accepting.',
  },
];
