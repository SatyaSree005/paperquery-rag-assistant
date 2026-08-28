import time

_latencies_ms = []
_costs_usd = []

INPUT_COST_PER_1M = 0.15
OUTPUT_COST_PER_1M = 0.75

def record_request(latency_ms, input_tokens=0, output_tokens=0):
	_latencies_ms.append(latency_ms)
	cost = (input_tokens / 1000000 * INPUT_COST_PER_1M) + (output_tokens / 1000000 * OUTPUT_COST_PER_1M)
	_costs_usd.append(cost)
	return cost

def _percentile(data, pct):
	if not data:
		return 0
	sorted_data = sorted(data)
	idx = min(int(len(sorted_data) * pct / 100), len(sorted_data) - 1)
	return sorted_data[idx]

def get_stats():
	return {
		'total_requests': len(_latencies_ms),
		'latency_p50_ms': round(_percentile(_latencies_ms, 50), 1),
		'latency_p95_ms': round(_percentile(_latencies_ms, 95), 1),
		'total_cost_usd': round(sum(_costs_usd), 6),
		'avg_cost_per_request_usd': round(sum(_costs_usd) / len(_costs_usd), 6) if _costs_usd else 0
	}
