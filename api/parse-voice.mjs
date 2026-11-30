import { parseVoiceWithAi } from '../shared/aiGateway.mjs';

export default async function handler(req, res) {
  if (req.method !== 'POST') {
    return res.status(405).json({ error: 'Method not allowed' });
  }
  try {
    const { transcript, language = 'hinglish', customers = [], products = [] } = req.body || {};
    const result = await parseVoiceWithAi({ transcript, language, customers, products });
    return res.status(200).json(result);
  } catch (err) {
    return res.status(500).json({
      error: err instanceof Error ? err.message : 'Voice parsing failed',
    });
  }
}
