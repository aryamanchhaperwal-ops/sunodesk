import { answerAssistantWithAi } from '../shared/aiGateway.mjs';

export default async function handler(req, res) {
  if (req.method !== 'POST') {
    return res.status(405).json({ error: 'Method not allowed' });
  }
  try {
    const { question, language = 'hinglish', snapshot } = req.body || {};
    const result = await answerAssistantWithAi({ question, language, snapshot });
    return res.status(200).json(result);
  } catch (err) {
    return res.status(500).json({
      error: err instanceof Error ? err.message : 'Assistant query failed',
    });
  }
}
