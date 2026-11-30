import 'dotenv/config';
import cors from 'cors';
import express from 'express';
import { answerAssistantWithAi, parseVoiceWithAi } from '../shared/aiGateway.mjs';

const app = express();
const port = Number(process.env.API_PORT || 8787);

app.use(cors());
app.use(express.json({ limit: '1mb' }));

app.get('/api/health', (_req, res) => {
  res.json({
    ok: true,
    service: 'sunodesk-api',
    llmConfigured: Boolean(process.env.GEMINI_API_KEY || process.env.OPENAI_API_KEY),
  });
});

app.post('/api/parse-voice', async (req, res) => {
  try {
    const { transcript, language = 'hinglish', customers = [], products = [] } = req.body || {};
    const result = await parseVoiceWithAi({ transcript, language, customers, products });
    res.json(result);
  } catch (err) {
    res.status(500).json({
      error: err instanceof Error ? err.message : 'Voice parsing failed',
    });
  }
});

app.post('/api/assistant', async (req, res) => {
  try {
    const { question, language = 'hinglish', snapshot } = req.body || {};
    const result = await answerAssistantWithAi({ question, language, snapshot });
    res.json(result);
  } catch (err) {
    res.status(500).json({
      error: err instanceof Error ? err.message : 'Assistant query failed',
    });
  }
});

app.listen(port, () => {
  console.log(`[SunoDesk API] listening on http://localhost:${port}`);
});
