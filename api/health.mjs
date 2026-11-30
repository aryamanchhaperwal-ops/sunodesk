export default function handler(_req, res) {
  return res.status(200).json({
    ok: true,
    service: 'sunodesk-api',
    llmConfigured: Boolean(process.env.GEMINI_API_KEY || process.env.OPENAI_API_KEY),
  });
}
