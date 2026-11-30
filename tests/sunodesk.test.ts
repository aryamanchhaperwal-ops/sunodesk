import { describe, expect, it } from 'vitest';
import { parseVoiceTranscriptDeterministic } from '../shared/parserCore.mjs';
import {
  answerBusinessQueryDeterministic,
  computeBusinessMetrics,
} from '../shared/analyticsCore.mjs';
import { createDemoSnapshot } from '../src/data/demoSeed';

describe('SunoDesk Multilingual Voice Transaction Parser', () => {
  const demo = createDemoSnapshot();

  it('parses Hinglish credit sale with customer, amount, pending status, and due date', () => {
    const res = parseVoiceTranscriptDeterministic(
      'Aaj Rahul ko 500 rupaye ka samaan diya, payment Friday ko aayegi.',
      { customers: demo.customers, products: demo.products }
    );
    expect(res.intent).toBe('record_transaction');
    expect(res.transactionType).toBe('credit_sale');
    expect(res.customerName).toBe('Rahul Verma');
    expect(res.amount).toBe(500);
    expect(res.paymentStatus).toBe('pending');
    expect(res.dueDateLabel).toBe('Friday');
    expect(res.dueDate).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });

  it('parses English purchase with comma-formatted amount', () => {
    const res = parseVoiceTranscriptDeterministic('Record a purchase of 2,000 rupees.', {
      customers: demo.customers,
      products: demo.products,
    });
    expect(res.intent).toBe('record_transaction');
    expect(res.transactionType).toBe('purchase');
    expect(res.amount).toBe(2000);
    expect(res.category).toBe('Business Purchase');
  });

  it('parses Hinglish expense command', () => {
    const res = parseVoiceTranscriptDeterministic('Maine aaj 800 rupaye ka kharcha kiya.', {
      customers: demo.customers,
      products: demo.products,
    });
    expect(res.intent).toBe('record_transaction');
    expect(res.transactionType).toBe('expense');
    expect(res.amount).toBe(800);
  });

  it('parses Devanagari Hindi payment received command', () => {
    const res = parseVoiceTranscriptDeterministic('आज सुनीता से 1500 रुपये पेमेंट मिला', {
      customers: demo.customers,
      products: demo.products,
    });
    expect(res.intent).toBe('record_transaction');
    expect(res.transactionType).toBe('payment_received');
    expect(res.amount).toBe(1500);
  });

  it('requests clarification instead of guessing missing amount', () => {
    const res = parseVoiceTranscriptDeterministic('Rahul ko samaan diya', {
      customers: demo.customers,
      products: demo.products,
    });
    expect(res.intent).toBe('clarification_needed');
    expect(res.amount).toBeNull();
    expect(res.missingFields).toContain('amount');
    expect(res.clarificationQuestion).toBeTruthy();
  });

  it('routes business analytics questions to assistant', () => {
    const res = parseVoiceTranscriptDeterministic('How much did I earn today?', {
      customers: demo.customers,
      products: demo.products,
    });
    expect(res.intent).toBe('analytics_query');
  });
});

describe('SunoDesk Grounded Business Analytics', () => {
  const demo = createDemoSnapshot();

  it('computes accurate KPIs from demo snapshot', () => {
    const metrics = computeBusinessMetrics(demo);
    // Today demo sales: 1620 (Meera) + 880 (Rahul) + 1240 (Walk-in) = 3740
    expect(metrics.todaySales).toBe(3740);
    // Today demo expense: 650 (Tempo)
    expect(metrics.todayExpenses).toBe(650);
    // Low stock products: Atta (6<=10), Oil (4<=12), Tea (5<=8), Butter (3<=8) = 4
    expect(metrics.lowStockProducts.length).toBe(4);
    // Outstanding: Rahul 1850 + Sunita 3400 + Imran 920 + Vikram 2750 = 8920
    expect(metrics.totalOutstanding).toBe(8920);
  });

  it('answers pending customer and low-stock queries strictly from records', () => {
    const pendingReply = answerBusinessQueryDeterministic(
      'Which customers have pending payments?',
      demo
    );
    expect(pendingReply.text).toContain('Sunita Devi');
    expect(pendingReply.text).toContain('8,920');

    const lowStockReply = answerBusinessQueryDeterministic(
      'Which products are running low?',
      demo
    );
    expect(lowStockReply.text).toContain('Aashirvaad Atta 10kg');
    expect(lowStockReply.text).toContain('Fortune Mustard Oil 1L');
  });
});
