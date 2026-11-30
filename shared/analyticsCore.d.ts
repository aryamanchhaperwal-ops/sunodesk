import type { BusinessSnapshot } from '@/types/domain';

export interface BusinessMetrics {
  todaySales: number;
  todayExpenses: number;
  todayProfit: number;
  weekSales: number;
  weekExpenses: number;
  thisMonthSales: number;
  lastMonthSales: number;
  totalSalesAll: number;
  totalExpensesAll: number;
  totalPurchasesAll: number;
  estimatedProfit: number;
  totalOutstanding: number;
  outstandingCustomers: BusinessSnapshot['customers'];
  overduePayments: BusinessSnapshot['payments'];
  lowStockProducts: BusinessSnapshot['products'];
  totalProductsCount: number;
  totalStockUnits: number;
  weeklySeries: Array<{ day: string; sales: number; expenses: number }>;
}

export function computeBusinessMetrics(snapshot: BusinessSnapshot, now?: Date): BusinessMetrics;
export function answerBusinessQueryDeterministic(
  question: string,
  snapshot: BusinessSnapshot,
  now?: Date
): {
  text: string;
  metricsUsed: Array<{ label: string; value: string }>;
};
