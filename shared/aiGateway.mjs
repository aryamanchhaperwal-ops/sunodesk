import { parseVoiceTranscriptDeterministic } from './parserCore.mjs';
import {
  answerBusinessQueryDeterministic,
  computeBusinessMetrics,
} from './analyticsCore.mjs';

function buildParserPrompt(transcript, language, customers, products) {
  const customerNames = (customers || []).map((c) => c.name).join(', ') || 'None';
  const productNames = (products || []).map((p) => p.name).join(', ') || 'None';
  const today = new Date().toISOString().slice(0, 10);

  return `You are SunoDesk's financial transaction parser for Indian small businesses.
Today's date is ${today}. Language hint: ${language}.
Known customers: ${customerNames}.
Known products: ${productNames}.

Parse this spoken/typed instruction into strict JSON:
"${transcript}"

Rules:
- Support Hindi (Devanagari), English (en-IN), and Hinglish code-mixed speech.
- Never invent an amount or customer name if missing.
- If the utterance is a business analytics question (e.g. "How much did I earn today?"), set intent="analytics_query".
- If transaction type or amount is missing/ambiguous, set intent="clarification_needed" and provide a concise clarificationQuestion.
- Return ONLY raw JSON with keys:
  intent ("record_transaction"|"analytics_query"|"clarification_needed"),
  transactionType ("sale"|"credit_sale"|"purchase"|"expense"|"payment_received"),
  amount (number|null),
  customerName (string|null),
  productName (string|null),
  quantity (number),
  category (string),
  description (string),
  paymentStatus ("paid"|"pending"|"overdue"),
  dueDate ("YYYY-MM-DD"|null),
  dueDateLabel (string|null),
  missingFields (string[]),
  clarificationQuestion (string|null),
  summaryEnglish (string),
  summaryHindi (string).`;
}

async function callGeminiJson(prompt) {
  const apiKey = process.env.GEMINI_API_KEY;
  if (!apiKey) return null;
  const model = process.env.GEMINI_MODEL || 'gemini-2.5-flash';
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(
    model
  )}:generateContent?key=${encodeURIComponent(apiKey)}`;

  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      contents: [{ parts: [{ text: prompt }] }],
      generationConfig: {
        temperature: 0.1,
        responseMimeType: 'application/json',
      },
    }),
  });
  if (!res.ok) return null;
  const data = await res.json();
  const rawText = data?.candidates?.[0]?.content?.parts?.[0]?.text;
  if (!rawText) return null;
  return JSON.parse(rawText);
}

async function callOpenAiJson(prompt) {
  const apiKey = process.env.OPENAI_API_KEY;
  if (!apiKey) return null;
  const model = process.env.OPENAI_MODEL || 'gpt-4o-mini';

  const res = await fetch('https://api.openai.com/v1/chat/completions', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${apiKey}`,
    },
    body: JSON.stringify({
      model,
      temperature: 0.1,
      response_format: { type: 'json_object' },
      messages: [
        { role: 'system', content: 'You output strict valid JSON only.' },
        { role: 'user', content: prompt },
      ],
    }),
  });
  if (!res.ok) return null;
  const data = await res.json();
  const content = data?.choices?.[0]?.message?.content;
  if (!content) return null;
  return JSON.parse(content);
}

export async function parseVoiceWithAi({ transcript, language, customers, products }) {
  const prompt = buildParserPrompt(transcript, language, customers, products);

  try {
    const llmResult = (await callGeminiJson(prompt)) || (await callOpenAiJson(prompt));
    if (llmResult && llmResult.intent) {
      return {
        intent: llmResult.intent,
        transactionType: llmResult.transactionType || 'sale',
        amount: llmResult.amount !== null && llmResult.amount !== undefined ? Number(llmResult.amount) : null,
        customerName: llmResult.customerName || null,
        productName: llmResult.productName || null,
        quantity: Number(llmResult.quantity || 1),
        category: llmResult.category || 'General',
        description: llmResult.description || transcript,
        paymentStatus: llmResult.paymentStatus || (llmResult.transactionType === 'credit_sale' ? 'pending' : 'paid'),
        dueDate: llmResult.dueDate || null,
        dueDateLabel: llmResult.dueDateLabel || null,
        missingFields: Array.isArray(llmResult.missingFields) ? llmResult.missingFields : [],
        clarificationQuestion: llmResult.clarificationQuestion || null,
        confidence: 0.94,
        engine: 'llm',
        summaryHindi: llmResult.summaryHindi || '',
        summaryEnglish: llmResult.summaryEnglish || '',
      };
    }
  } catch {
    // Fall back safely to deterministic multilingual parser
  }

  return parseVoiceTranscriptDeterministic(transcript, { customers, products });
}

export async function answerAssistantWithAi({ question, language, snapshot }) {
  const deterministic = answerBusinessQueryDeterministic(question, snapshot);
  const metrics = computeBusinessMetrics(snapshot);

  const groundedContext = {
    businessName: snapshot?.business?.name,
    todaySalesINR: metrics.todaySales,
    todayExpensesINR: metrics.todayExpenses,
    todayNetINR: metrics.todayProfit,
    weekSalesINR: metrics.weekSales,
    weekExpensesINR: metrics.weekExpenses,
    thisMonthSalesINR: metrics.thisMonthSales,
    lastMonthSalesINR: metrics.lastMonthSales,
    totalOutstandingINR: metrics.totalOutstanding,
    outstandingCustomers: metrics.outstandingCustomers.map((c) => ({
      name: c.name,
      balanceINR: c.outstanding_balance,
      dueDate: c.next_due_date,
    })),
    lowStockProducts: metrics.lowStockProducts.map((p) => ({
      name: p.name,
      stock: p.stock_quantity,
      unit: p.unit,
      threshold: p.low_stock_threshold,
    })),
  };

  const prompt = `You are SunoDesk AI Business Assistant. Answer the owner's question concisely using ONLY the verified database metrics below. Never invent or guess any number. Language preference: ${language}.
Metrics JSON: ${JSON.stringify(groundedContext)}
Question: "${question}"
Return strict JSON: { "text": string }`;

  try {
    const llmReply = (await callGeminiJson(prompt)) || (await callOpenAiJson(prompt));
    if (llmReply?.text) {
      return {
        text: llmReply.text,
        metricsUsed: deterministic.metricsUsed,
        engine: 'llm',
      };
    }
  } catch {
    // Fall back to deterministic grounded answer
  }

  return {
    ...deterministic,
    engine: 'deterministic',
  };
}
