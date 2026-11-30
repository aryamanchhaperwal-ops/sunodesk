// Shared deterministic multilingual parser (Hindi, English, Hinglish)
// Used both as server-side validation/fallback and client-side zero-latency fallback.

const HINDI_DIGIT_MAP = {
  '०': '0',
  '१': '1',
  '२': '2',
  '३': '3',
  '४': '4',
  '५': '5',
  '६': '6',
  '७': '7',
  '८': '8',
  '९': '9',
};

const WEEKDAYS = [
  { names: ['sunday', 'sun', 'ravivar', 'रविवार', 'itvaar', 'इतवार'], day: 0, label: 'Sunday' },
  { names: ['monday', 'mon', 'somvar', 'सोमवार'], day: 1, label: 'Monday' },
  { names: ['tuesday', 'tue', 'tues', 'mangalvar', 'मंगलवार'], day: 2, label: 'Tuesday' },
  { names: ['wednesday', 'wed', 'budhvar', 'बुधवार'], day: 3, label: 'Wednesday' },
  { names: ['thursday', 'thu', 'thurs', 'guruvar', 'गुरुवार', 'veervar'], day: 4, label: 'Thursday' },
  { names: ['friday', 'fri', 'shukravar', 'शुक्रवार'], day: 5, label: 'Friday' },
  { names: ['saturday', 'sat', 'shanivar', 'शनिवार'], day: 6, label: 'Saturday' },
];

const NON_NAME_WORDS = new Set([
  'aaj', 'kal', 'parso', 'today', 'yesterday', 'tomorrow', 'maine', 'humne', 'shop', 'store',
  'record', 'add', 'sale', 'sell', 'sold', 'purchase', 'bought', 'buy', 'expense', 'kharcha',
  'kharch', 'payment', 'udhaar', 'udhar', 'credit', 'cash', 'upi', 'rupaye', 'rupees', 'rs',
  'inr', 'samaan', 'saman', 'goods', 'item', 'items', 'ko', 'se', 'ka', 'ke', 'ki', 'mein',
  'me', 'for', 'of', 'from', 'to', 'on', 'the', 'a', 'an', 'friday', 'monday', 'tuesday',
  'wednesday', 'thursday', 'saturday', 'sunday', 'packet', 'pack', 'kg', 'litre', 'liter',
  'bottle', 'bottles', 'bag', 'bags', 'piece', 'pieces', 'pcs', 'diya', 'liya', 'mila',
  'mile', 'aayi', 'aayegi', 'aaegi', 'becha', 'kharida', 'kiya', 'hua', 'hai', 'tha',
  'आज', 'कल', 'मैंने', 'को', 'से', 'का', 'के', 'की', 'में', 'रुपये', 'सामान', 'उधार', 'खर्च', 'खर्चा',
  'बेचा', 'खरीदा', 'दिया', 'लिया', 'मिला', 'पेमेंट',
]);

export function normalizeNumerals(input) {
  return String(input || '').replace(/[०-९]/g, (ch) => HINDI_DIGIT_MAP[ch] ?? ch);
}

function toYmd(date) {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, '0');
  const d = String(date.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function resolveDueDate(text, baseDate = new Date()) {
  const lower = normalizeNumerals(text).toLowerCase();

  if (/\b(kal|tomorrow|कल)\b/i.test(lower) && !/\b(aaj|today)\b/i.test(lower)) {
    const d = new Date(baseDate);
    d.setDate(d.getDate() + 1);
    return { dueDate: toYmd(d), dueDateLabel: 'Tomorrow' };
  }

  if (/\b(parso|day after tomorrow|परसों)\b/i.test(lower)) {
    const d = new Date(baseDate);
    d.setDate(d.getDate() + 2);
    return { dueDate: toYmd(d), dueDateLabel: 'In 2 days' };
  }

  if (/\b(next week|agle hafte|अगले हफ्ते)\b/i.test(lower)) {
    const d = new Date(baseDate);
    d.setDate(d.getDate() + 7);
    return { dueDate: toYmd(d), dueDateLabel: 'Next week' };
  }

  for (const wd of WEEKDAYS) {
    for (const token of wd.names) {
      const escaped = token.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      const re = new RegExp(`(?:^|\\s)${escaped}(?:$|\\s|[,.!?])`, 'i');
      if (re.test(lower)) {
        const d = new Date(baseDate);
        const currentDay = d.getDay();
        let diff = (wd.day - currentDay + 7) % 7;
        if (diff === 0) diff = 7;
        d.setDate(d.getDate() + diff);
        return { dueDate: toYmd(d), dueDateLabel: wd.label };
      }
    }
  }

  const inDaysMatch = lower.match(/\bin\s+(\d+)\s+days?\b|\b(\d+)\s+din\s+(?:baad|mein)\b/);
  if (inDaysMatch) {
    const num = Number(inDaysMatch[1] || inDaysMatch[2]);
    if (Number.isFinite(num) && num > 0 && num <= 365) {
      const d = new Date(baseDate);
      d.setDate(d.getDate() + num);
      return { dueDate: toYmd(d), dueDateLabel: `In ${num} days` };
    }
  }

  return { dueDate: null, dueDateLabel: null };
}

export function extractAmount(text) {
  const normalized = normalizeNumerals(text);

  // Explicit currency clues first
  const currencyPatterns = [
    /(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d{1,2})?)/i,
    /([\d,]+(?:\.\d{1,2})?)\s*(?:rupaye|rupees?|rs\.?|inr|रुपये|रुपए|₹)/i,
    /\b(?:of|for|worth|ka|ke|ki|mein|me)\s+([\d,]+(?:\.\d{1,2})?)\b/i,
  ];

  for (const pattern of currencyPatterns) {
    const m = normalized.match(pattern);
    if (m && m[1]) {
      const val = Number(m[1].replace(/,/g, ''));
      if (Number.isFinite(val) && val > 0) return val;
    }
  }

  // Fallback: standalone numbers >= 10 (avoid confusing small quantities like "2 packet" with ₹2)
  const allNumbers = [...normalized.matchAll(/\b([\d,]+(?:\.\d{1,2})?)\b/g)]
    .map((m) => Number(m[1].replace(/,/g, '')))
    .filter((n) => Number.isFinite(n) && n > 0);

  if (allNumbers.length === 1 && allNumbers[0] >= 5) {
    return allNumbers[0];
  }
  if (allNumbers.length > 1) {
    // Prefer the largest number if there's a quantity + total price
    return Math.max(...allNumbers);
  }
  return null;
}

export function extractQuantity(text) {
  const normalized = normalizeNumerals(text);
  const qtyMatch = normalized.match(
    /\b(\d+(?:\.\d+)?)\s*(?:packets?|packs?|pcs?|pieces?|bags?|bottles?|kg|kilo|litres?|liters?|units?|पैकेट|किलो|बोतल)\b/i
  );
  if (qtyMatch) {
    const q = Number(qtyMatch[1]);
    if (Number.isFinite(q) && q > 0) return q;
  }
  return 1;
}

const HINDI_NAME_ALIASES = {
  'राहुल': 'rahul',
  'सुनीता': 'sunita',
  'इमरान': 'imran',
  'मीरा': 'meera',
  'विक्रम': 'vikram',
};

function normalizeTextForNameLookup(text) {
  let out = text.toLowerCase();
  for (const [hi, roman] of Object.entries(HINDI_NAME_ALIASES)) {
    out = out.replaceAll(hi, roman);
  }
  return out;
}

function matchKnownCustomer(text, customers = []) {
  const lower = normalizeTextForNameLookup(text);
  for (const c of customers) {
    const full = (c.name || '').trim();
    if (!full) continue;
    if (lower.includes(full.toLowerCase())) return full;
    const first = full.split(/\s+/)[0];
    if (first && first.length >= 3) {
      const re = new RegExp(`(?:^|[\\s,.!?])${first.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\$&')}(?=$|[\\s,.!?])`, 'i');
      if (re.test(lower)) return full;
    }
  }
  return null;
}

function extractCustomerFallback(text) {
  // Patterns like "Rahul ko", "from Rahul", "to Rahul", "Rahul se", "राहुल को", "सुनीता से"
  const patterns = [
    /(?:^|\s)([A-Za-z\u0900-\u097F]{2,24})\s+(?:ko|se|ji\s+ko|ji\s+se|को|से)(?=$|\s|[,.!?])/i,
    /\b(?:to|from)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b/,
  ];

  for (const re of patterns) {
    const m = text.match(re);
    if (m && m[1]) {
      const candidate = m[1].trim();
      if (!NON_NAME_WORDS.has(candidate.toLowerCase())) {
        return candidate.charAt(0).toUpperCase() + candidate.slice(1);
      }
    }
  }
  return null;
}

function matchKnownProduct(text, products = []) {
  const lower = text.toLowerCase();
  let best = null;
  let bestScore = 0;

  for (const p of products) {
    const name = (p.name || '').trim();
    if (!name) continue;
    if (lower.includes(name.toLowerCase())) {
      return name;
    }
    const tokens = name
      .toLowerCase()
      .split(/\s+/)
      .filter((t) => t.length >= 3 && !/^\d/.test(t));
    let matches = 0;
    for (const t of tokens) {
      if (lower.includes(t)) matches += 1;
    }
    if (matches > bestScore) {
      bestScore = matches;
      best = name;
    }
  }

  return bestScore >= 1 ? best : null;
}

function hasPhrase(text, terms) {
  const pattern = new RegExp(
    `(?:^|[\\s,.!?])(?:${terms.join('|')})(?=$|[\\s,.!?])`,
    'i'
  );
  return pattern.test(text);
}

function isAnalyticsQuestion(text) {
  const lower = text.toLowerCase().trim();
  const hasQuestionWord = hasPhrase(lower, [
    'how much', 'what were', 'what was', 'which', 'compare',
    'kitna', 'kitni', 'kitne', 'kaun', 'kya', 'total', 'show me',
    'batao', 'bataiye', 'कितना', 'कितनी', 'कौन', 'बताओ',
  ]);
  const hasQueryTopic = hasPhrase(lower, [
    'earn', 'earned', 'profit', 'kamai', 'sales', 'bikri', 'pending',
    'udhaar', 'overdue', 'low stock', 'running low', 'inventory',
    'last month', 'this week', 'today', 'aaj',
  ]);
  const isCommand = hasPhrase(lower, [
    'record', 'add', 'create', 'log', 'diya', 'becha', 'kharida',
    'kharcha', 'kharch', 'mila', 'received', 'दिया', 'बेचा', 'खरीदा', 'मिला',
  ]);
  return (hasQuestionWord && hasQueryTopic && !isCommand) || lower.endsWith('?');
}

function detectExpenseCategory(text) {
  const lower = text.toLowerCase();
  if (/bijli|electricity|light|bill|बिजली|बिल/i.test(lower)) return 'Electricity & Utilities';
  if (/rent|kiraya|किराया/i.test(lower)) return 'Shop Rent';
  if (/salary|staff|helper|mazdoor|वेतन|सैलरी/i.test(lower)) return 'Staff & Wages';
  if (/tempo|auto|petrol|diesel|transport|delivery|bhada|भाड़ा/i.test(lower)) return 'Transport & Delivery';
  if (/chai|tea|snacks|nashta|चाय/i.test(lower)) return 'Refreshments';
  return 'General Expense';
}

export function parseVoiceTranscriptDeterministic(transcript, context = {}) {
  const raw = String(transcript || '').trim();
  const customers = context.customers || [];
  const products = context.products || [];

  if (!raw) {
    return {
      intent: 'clarification_needed',
      transactionType: 'sale',
      amount: null,
      customerName: null,
      productName: null,
      quantity: 1,
      category: 'General',
      description: '',
      paymentStatus: 'paid',
      dueDate: null,
      dueDateLabel: null,
      missingFields: ['transcript'],
      clarificationQuestion: 'Please speak or type a business command or question.',
      confidence: 0,
      engine: 'deterministic',
      summaryHindi: 'कृपया अपनी बात दोबारा बोलें या लिखें।',
      summaryEnglish: 'Please speak or type a business command or question.',
    };
  }

  if (isAnalyticsQuestion(raw)) {
    return {
      intent: 'analytics_query',
      transactionType: 'sale',
      amount: null,
      customerName: null,
      productName: null,
      quantity: 1,
      category: 'Analytics Query',
      description: raw,
      paymentStatus: 'paid',
      dueDate: null,
      dueDateLabel: null,
      missingFields: [],
      clarificationQuestion: null,
      confidence: 0.9,
      engine: 'deterministic',
      summaryHindi: 'बिज़नेस डेटा से जवाब निकाला जा रहा है।',
      summaryEnglish: 'Routing question to live Business Assistant.',
    };
  }

  const lower = normalizeNumerals(raw).toLowerCase();
  const amount = extractAmount(raw);
  const quantity = extractQuantity(raw);
  const { dueDate, dueDateLabel } = resolveDueDate(raw);
  const customerName = matchKnownCustomer(raw, customers) || extractCustomerFallback(raw);
  const productName = matchKnownProduct(raw, products);

  const hasCreditCue =
    hasPhrase(lower, [
      'udhaar', 'udhar', 'credit', 'pending', 'baaki', 'baki', 'aayegi', 'aaegi',
      'due', 'baad\\s+mein', 'later', 'उधार', 'बाकी', 'आएगी',
    ]) || Boolean(dueDate);
  const hasPaymentReceivedCue = hasPhrase(lower, [
    'payment\\s+received', 'received\\s+payment', 'mila', 'mile', 'aaya', 'aaye',
    'vasool', 'chukaya', 'settled', 'paid\\s+back', 'मिला', 'मिले', 'आया', 'चुकाया',
  ]);
  const hasPurchaseCue = hasPhrase(lower, [
    'purchase', 'purchased', 'buy', 'bought', 'restock', 'stock\\s+liya',
    'kharida', 'khareeda', 'wholesale', 'माल\\s+लिया', 'खरीदा',
  ]);
  const hasExpenseCue = hasPhrase(lower, [
    'expense', 'spent', 'spend', 'kharcha', 'kharch', 'bhada', 'bijli',
    'rent', 'salary', 'bill', 'खर्च', 'खर्चा',
  ]);
  const hasSaleCue = hasPhrase(lower, [
    'sale', 'sell', 'sold', 'becha', 'bechi', 'samaan\\s+diya', 'saman\\s+diya',
    'diya', 'दिया', 'बेचा', 'सामान',
  ]);

  let transactionType = null;
  if (hasPaymentReceivedCue) {
    transactionType = 'payment_received';
  } else if (hasExpenseCue) {
    transactionType = 'expense';
  } else if (hasPurchaseCue) {
    transactionType = 'purchase';
  } else if (hasCreditCue && (hasSaleCue || customerName)) {
    transactionType = 'credit_sale';
  } else if (hasSaleCue) {
    transactionType = hasCreditCue ? 'credit_sale' : 'sale';
  } else if (hasCreditCue) {
    transactionType = 'credit_sale';
  }

  const missingFields = [];
  if (!transactionType) missingFields.push('transactionType');
  if (amount === null) missingFields.push('amount');
  if ((transactionType === 'credit_sale' || transactionType === 'payment_received') && !customerName) {
    missingFields.push('customerName');
  }

  const resolvedType = transactionType || 'sale';
  const paymentStatus = resolvedType === 'credit_sale' ? 'pending' : 'paid';

  let category = 'Retail Sale';
  if (resolvedType === 'credit_sale') category = 'Credit Sale (Udhaar)';
  else if (resolvedType === 'purchase') category = 'Business Purchase';
  else if (resolvedType === 'expense') category = detectExpenseCategory(raw);
  else if (resolvedType === 'payment_received') category = 'Payment Received';

  let clarificationQuestion = null;
  if (missingFields.length > 0) {
    if (missingFields.includes('transactionType') && amount !== null) {
      clarificationQuestion = `Is ₹${amount.toLocaleString('en-IN')} a cash sale, credit sale (udhaar), expense, or stock purchase?`;
    } else if (missingFields.includes('amount')) {
      clarificationQuestion = customerName
        ? `What is the exact amount in ₹ for ${customerName}?`
        : 'What is the exact amount in ₹ for this transaction?';
    } else if (missingFields.includes('customerName')) {
      clarificationQuestion =
        resolvedType === 'credit_sale'
          ? 'Which customer is this credit sale (udhaar) for?'
          : 'Which customer made this payment?';
    }
  }

  const descriptionParts = [];
  if (quantity > 1) descriptionParts.push(`${quantity}x`);
  if (productName) descriptionParts.push(productName);
  else if (resolvedType === 'credit_sale') descriptionParts.push('Goods sold on credit');
  else if (resolvedType === 'sale') descriptionParts.push('Counter sale');
  else if (resolvedType === 'purchase') descriptionParts.push('Business stock purchase');
  else if (resolvedType === 'expense') descriptionParts.push(category);
  else if (resolvedType === 'payment_received') descriptionParts.push('Pending balance settlement');
  if (customerName && resolvedType !== 'expense' && resolvedType !== 'purchase') {
    descriptionParts.push(`— ${customerName}`);
  }
  const description = descriptionParts.join(' ');

  const amtText = amount !== null ? `₹${amount.toLocaleString('en-IN')}` : 'amount missing';
  const summaryEnglish =
    resolvedType === 'credit_sale'
      ? `Credit sale of ${amtText}${customerName ? ` to ${customerName}` : ''}${dueDateLabel ? ` (due ${dueDateLabel})` : ''}`
      : resolvedType === 'purchase'
        ? `Business purchase of ${amtText}${productName ? ` for ${productName}` : ''}`
        : resolvedType === 'expense'
          ? `${category} of ${amtText}`
          : resolvedType === 'payment_received'
            ? `Payment received of ${amtText}${customerName ? ` from ${customerName}` : ''}`
            : `Cash/UPI sale of ${amtText}${customerName ? ` to ${customerName}` : ''}`;

  const summaryHindi =
    resolvedType === 'credit_sale'
      ? `${customerName || 'ग्राहक'} को ${amtText} का उधार सामान${dueDateLabel ? ` (भुगतान: ${dueDateLabel})` : ''}`
      : resolvedType === 'purchase'
        ? `${amtText} की स्टॉक खरीदारी`
        : resolvedType === 'expense'
          ? `${amtText} का खर्च (${category})`
          : resolvedType === 'payment_received'
            ? `${customerName || 'ग्राहक'} से ${amtText} पेमेंट प्राप्त`
            : `${amtText} की बिक्री`;

  return {
    intent: missingFields.length > 0 ? 'clarification_needed' : 'record_transaction',
    transactionType: resolvedType,
    amount,
    customerName,
    productName,
    quantity,
    category,
    description,
    paymentStatus,
    dueDate,
    dueDateLabel,
    missingFields,
    clarificationQuestion,
    confidence: missingFields.length === 0 ? 0.88 : 0.45,
    engine: 'deterministic',
    summaryHindi,
    summaryEnglish,
  };
}
