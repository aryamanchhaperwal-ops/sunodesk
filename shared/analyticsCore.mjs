// Grounded business analytics calculator.
// All figures are derived strictly from stored database records — never fabricated.

function sameDay(iso, ref = new Date()) {
  const d = new Date(iso);
  return (
    d.getFullYear() === ref.getFullYear() &&
    d.getMonth() === ref.getMonth() &&
    d.getDate() === ref.getDate()
  );
}

function formatInr(n) {
  const safe = Number.isFinite(n) ? n : 0;
  return `₹${safe.toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
}

export function computeBusinessMetrics(snapshot, now = new Date()) {
  const transactions = snapshot?.transactions || [];
  const customers = snapshot?.customers || [];
  const products = snapshot?.products || [];
  const payments = snapshot?.payments || [];

  const isSale = (t) => t.type === 'sale' || t.type === 'credit_sale';
  const isOutflow = (t) => t.type === 'expense' || t.type === 'purchase';

  const todaySales = transactions
    .filter((t) => isSale(t) && sameDay(t.transaction_date, now))
    .reduce((sum, t) => sum + Number(t.amount || 0), 0);

  const todayExpenses = transactions
    .filter((t) => t.type === 'expense' && sameDay(t.transaction_date, now))
    .reduce((sum, t) => sum + Number(t.amount || 0), 0);

  const weekStart = new Date(now);
  weekStart.setDate(now.getDate() - 6);
  weekStart.setHours(0, 0, 0, 0);

  const weekSales = transactions
    .filter((t) => isSale(t) && new Date(t.transaction_date) >= weekStart)
    .reduce((sum, t) => sum + Number(t.amount || 0), 0);

  const weekExpenses = transactions
    .filter((t) => isOutflow(t) && new Date(t.transaction_date) >= weekStart)
    .reduce((sum, t) => sum + Number(t.amount || 0), 0);

  const curMonth = now.getMonth();
  const curYear = now.getFullYear();
  const prevMonthDate = new Date(curYear, curMonth - 1, 1);
  const prevMonth = prevMonthDate.getMonth();
  const prevYear = prevMonthDate.getFullYear();

  const thisMonthSales = transactions
    .filter((t) => {
      if (!isSale(t)) return false;
      const d = new Date(t.transaction_date);
      return d.getMonth() === curMonth && d.getFullYear() === curYear;
    })
    .reduce((sum, t) => sum + Number(t.amount || 0), 0);

  const lastMonthSales = transactions
    .filter((t) => {
      if (!isSale(t)) return false;
      const d = new Date(t.transaction_date);
      return d.getMonth() === prevMonth && d.getFullYear() === prevYear;
    })
    .reduce((sum, t) => sum + Number(t.amount || 0), 0);

  const totalSalesAll = transactions
    .filter(isSale)
    .reduce((sum, t) => sum + Number(t.amount || 0), 0);

  const totalExpensesAll = transactions
    .filter((t) => t.type === 'expense')
    .reduce((sum, t) => sum + Number(t.amount || 0), 0);

  const totalPurchasesAll = transactions
    .filter((t) => t.type === 'purchase')
    .reduce((sum, t) => sum + Number(t.amount || 0), 0);

  const outstandingCustomers = customers.filter((c) => Number(c.outstanding_balance || 0) > 0);
  const totalOutstanding = outstandingCustomers.reduce(
    (sum, c) => sum + Number(c.outstanding_balance || 0),
    0
  );

  const overduePayments = payments.filter((p) => p.status === 'overdue');
  const lowStockProducts = products.filter(
    (p) => Number(p.stock_quantity || 0) <= Number(p.low_stock_threshold || 0)
  );

  // Weekly 7-day chart series
  const weeklySeries = [];
  for (let i = 6; i >= 0; i--) {
    const dayDate = new Date(now);
    dayDate.setDate(now.getDate() - i);
    const label = dayDate.toLocaleDateString('en-IN', { weekday: 'short' });
    const daySales = transactions
      .filter((t) => isSale(t) && sameDay(t.transaction_date, dayDate))
      .reduce((sum, t) => sum + Number(t.amount || 0), 0);
    const dayExpense = transactions
      .filter((t) => isOutflow(t) && sameDay(t.transaction_date, dayDate))
      .reduce((sum, t) => sum + Number(t.amount || 0), 0);
    weeklySeries.push({
      day: label,
      sales: daySales,
      expenses: dayExpense,
    });
  }

  return {
    todaySales,
    todayExpenses,
    todayProfit: todaySales - todayExpenses,
    weekSales,
    weekExpenses,
    thisMonthSales,
    lastMonthSales,
    totalSalesAll,
    totalExpensesAll,
    totalPurchasesAll,
    estimatedProfit: totalSalesAll - totalExpensesAll - totalPurchasesAll,
    totalOutstanding,
    outstandingCustomers,
    overduePayments,
    lowStockProducts,
    totalProductsCount: products.length,
    totalStockUnits: products.reduce((s, p) => s + Number(p.stock_quantity || 0), 0),
    weeklySeries,
  };
}

export function answerBusinessQueryDeterministic(question, snapshot, now = new Date()) {
  const q = String(question || '').toLowerCase();
  const m = computeBusinessMetrics(snapshot, now);
  const bizName = snapshot?.business?.name || 'your business';

  if (/\b(today|aaj|earn|earned|kamai|profit)\b/.test(q) && !/week|month/.test(q)) {
    return {
      text: `For ${bizName} today: Total Sales are ${formatInr(m.todaySales)}, Expenses are ${formatInr(m.todayExpenses)}, and Today's Net Earnings are ${formatInr(m.todayProfit)}. Overall net profit across all recorded transactions is ${formatInr(m.estimatedProfit)}.`,
      metricsUsed: [
        { label: "Today's Sales", value: formatInr(m.todaySales) },
        { label: "Today's Expenses", value: formatInr(m.todayExpenses) },
        { label: "Today's Net", value: formatInr(m.todayProfit) },
      ],
    };
  }

  if (/\b(week|hafta|hafte|7 days)\b/.test(q)) {
    return {
      text: `In the last 7 days, ${bizName} recorded ${formatInr(m.weekSales)} in total sales and ${formatInr(m.weekExpenses)} in expenses & stock purchases.`,
      metricsUsed: [
        { label: '7-Day Sales', value: formatInr(m.weekSales) },
        { label: '7-Day Outflow', value: formatInr(m.weekExpenses) },
      ],
    };
  }

  if (/\b(pending|udhaar|udhar|baaki|baki|due|overdue|customers?)\b/.test(q)) {
    if (m.outstandingCustomers.length === 0) {
      return {
        text: `Great news — no customers currently have pending balances in ${bizName}.`,
        metricsUsed: [{ label: 'Total Pending', value: '₹0' }],
      };
    }
    const list = m.outstandingCustomers
      .slice()
      .sort((a, b) => b.outstanding_balance - a.outstanding_balance)
      .map(
        (c) =>
          `${c.name} (${formatInr(c.outstanding_balance)}${c.next_due_date ? `, due ${c.next_due_date}` : ''})`
      )
      .join('; ');
    return {
      text: `${m.outstandingCustomers.length} customers have a combined pending balance of ${formatInr(m.totalOutstanding)}: ${list}.`,
      metricsUsed: [
        { label: 'Total Pending', value: formatInr(m.totalOutstanding) },
        { label: 'Customers Due', value: String(m.outstandingCustomers.length) },
        { label: 'Overdue Records', value: String(m.overduePayments.length) },
      ],
    };
  }

  if (/\b(low|stock|inventory|product|products|kam|khatam|alert)\b/.test(q)) {
    if (m.lowStockProducts.length === 0) {
      return {
        text: `All ${m.totalProductsCount} tracked inventory products are currently above their low-stock thresholds.`,
        metricsUsed: [{ label: 'Low-Stock Alerts', value: '0' }],
      };
    }
    const items = m.lowStockProducts
      .map((p) => `${p.name} (${p.stock_quantity} ${p.unit} left, threshold ${p.low_stock_threshold})`)
      .join('; ');
    return {
      text: `${m.lowStockProducts.length} products are running low on stock: ${items}.`,
      metricsUsed: [
        { label: 'Low-Stock Items', value: String(m.lowStockProducts.length) },
        { label: 'Total SKUs', value: String(m.totalProductsCount) },
      ],
    };
  }

  if (/\b(compare|month|mahina|mahine|last month|this month)\b/.test(q)) {
    const diff = m.thisMonthSales - m.lastMonthSales;
    const pct =
      m.lastMonthSales > 0 ? `${((diff / m.lastMonthSales) * 100).toFixed(1)}%` : 'N/A (no prior month sales)';
    const direction = diff >= 0 ? 'higher' : 'lower';
    return {
      text: `This month's sales are ${formatInr(m.thisMonthSales)} compared to ${formatInr(m.lastMonthSales)} last month — ${formatInr(Math.abs(diff))} ${direction} (${pct}).`,
      metricsUsed: [
        { label: 'This Month Sales', value: formatInr(m.thisMonthSales) },
        { label: 'Last Month Sales', value: formatInr(m.lastMonthSales) },
        { label: 'Difference', value: `${diff >= 0 ? '+' : '-'}${formatInr(Math.abs(diff))}` },
      ],
    };
  }

  return {
    text: `Live summary for ${bizName}: Today's sales ${formatInr(m.todaySales)}, total pending customer payments ${formatInr(m.totalOutstanding)} across ${m.outstandingCustomers.length} customers, ${m.lowStockProducts.length} low-stock alerts, and overall estimated profit ${formatInr(m.estimatedProfit)}.`,
    metricsUsed: [
      { label: "Today's Sales", value: formatInr(m.todaySales) },
      { label: 'Pending Udhaar', value: formatInr(m.totalOutstanding) },
      { label: 'Low-Stock Alerts', value: String(m.lowStockProducts.length) },
    ],
  };
}
