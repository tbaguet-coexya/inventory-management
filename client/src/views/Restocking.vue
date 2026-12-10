<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="card budget-card">
        <div class="budget-row">
          <label for="budget-slider" class="budget-label">{{ t('restocking.budgetSlider') }}</label>
          <strong class="budget-value">{{ money(budget) }}</strong>
        </div>
        <input
          id="budget-slider"
          type="range"
          class="budget-slider"
          min="0"
          :max="maxBudget"
          :step="BUDGET_STEP"
          v-model.number="budget"
          :disabled="maxBudget === 0"
        />
        <div class="budget-scale">
          <span>{{ money(0) }}</span>
          <span>{{ money(maxBudget) }}</span>
        </div>
      </div>

      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.budget') }}</div>
          <div class="stat-value">{{ money(budget) }}</div>
        </div>
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.allocated') }}</div>
          <div class="stat-value">{{ money(allocated) }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('restocking.remaining') }}</div>
          <div class="stat-value">{{ money(remaining) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.itemCount') }}</div>
          <div class="stat-value">{{ recommendations.length }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('restocking.leadTime') }}</div>
          <div class="stat-value">{{ t('restocking.days', { count: orderLeadTime }) }}</div>
        </div>
      </div>

      <div v-if="placedOrder" class="success-banner" role="status">
        <span>
          {{ t('restocking.orderPlaced', { orderNumber: placedOrder.order_number, date: formatDate(placedOrder.expected_delivery) }) }}
        </span>
        <router-link to="/orders">{{ t('restocking.viewOrders') }}</router-link>
      </div>
      <div v-if="submitError" class="error" role="alert">{{ submitError }}</div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.recommendations') }} ({{ recommendations.length }})</h3>
          <button
            type="button"
            class="place-order-btn"
            :disabled="recommendations.length === 0 || submitting"
            @click="placeOrder"
          >
            {{ submitting ? t('restocking.submitting') : t('restocking.placeOrder') }}
          </button>
        </div>
        <div class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('restocking.table.sku') }}</th>
                <th>{{ t('restocking.table.name') }}</th>
                <th>{{ t('restocking.table.trend') }}</th>
                <th class="num">{{ t('restocking.table.gap') }}</th>
                <th class="num">{{ t('restocking.table.quantity') }}</th>
                <th class="num">{{ t('restocking.table.unitCost') }}</th>
                <th class="num">{{ t('restocking.table.lineTotal') }}</th>
                <th class="num">{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="recommendations.length === 0">
                <td colspan="8" class="empty-row">
                  {{ candidates.length === 0 ? t('restocking.noCandidates') : t('restocking.empty') }}
                </td>
              </tr>
              <tr v-for="rec in recommendations" :key="rec.sku">
                <td><strong>{{ rec.sku }}</strong></td>
                <td>{{ translateProductName(rec.name) }}</td>
                <td>
                  <span :class="['badge', rec.trend]">{{ t(`trends.${rec.trend}`) }}</span>
                </td>
                <td class="num">{{ rec.gap.toLocaleString() }}</td>
                <td class="num">
                  <strong>{{ rec.quantity.toLocaleString() }}</strong>
                  <span v-if="rec.partial" class="partial-tag">{{ t('restocking.partial') }}</span>
                </td>
                <td class="num">{{ moneyPrecise(rec.unitCost) }}</td>
                <td class="num">{{ moneyPrecise(rec.lineTotal) }}</td>
                <td class="num">{{ t('restocking.days', { count: rec.leadTimeDays }) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { formatCurrency, formatCurrencyWithDecimals } from '../utils/currency'

const BUDGET_STEP = 500

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, currentLocale, translateProductName } = useI18n()

    const loading = ref(true)
    const error = ref(null)
    const forecasts = ref([])
    const budget = ref(0)
    const submitting = ref(false)
    const submitError = ref(null)
    const placedOrder = ref(null)

    const money = (amount) => formatCurrency(amount, currentCurrency.value)
    // Unit costs and line totals can have cents, so show decimals for USD
    const moneyPrecise = (amount) => formatCurrencyWithDecimals(amount, currentCurrency.value, 2)

    const formatDate = (dateString) => {
      const date = new Date(dateString)
      if (isNaN(date.getTime())) return '-'
      const locale = currentLocale.value === 'ja' ? 'ja-JP' : 'en-US'
      return date.toLocaleDateString(locale, { year: 'numeric', month: 'short', day: 'numeric' })
    }

    // Only items whose demand is forecast to grow need restocking
    const candidates = computed(() => {
      return forecasts.value
        .map(f => ({ ...f, gap: f.forecasted_demand - f.current_demand }))
        .filter(f => f.gap > 0)
    })

    // Ranking: 'increasing' trend first, then by gap value (gap * unit_cost) descending
    const rankedCandidates = computed(() => {
      return [...candidates.value].sort((a, b) => {
        const aInc = a.trend === 'increasing' ? 1 : 0
        const bInc = b.trend === 'increasing' ? 1 : 0
        if (aInc !== bInc) return bInc - aInc
        return b.gap * b.unit_cost - a.gap * a.unit_cost
      })
    })

    // Cost of covering every gap in full, rounded up to the next slider step
    const maxBudget = computed(() => {
      const total = candidates.value.reduce((sum, c) => sum + c.gap * c.unit_cost, 0)
      return Math.ceil(total / BUDGET_STEP) * BUDGET_STEP
    })

    // Greedy fill in integer cents to avoid floating-point drift; never exceeds budget
    const recommendations = computed(() => {
      let remainingCents = Math.max(0, Math.round(budget.value * 100))
      const result = []
      for (const c of rankedCandidates.value) {
        const unitCents = Math.round(c.unit_cost * 100)
        if (unitCents <= 0) continue
        const fullCents = unitCents * c.gap
        let quantity = 0
        if (fullCents <= remainingCents) {
          quantity = c.gap
        } else {
          // Partial line: buy what we can afford, then keep going so cheaper items can still fit
          quantity = Math.floor(remainingCents / unitCents)
        }
        if (quantity <= 0) continue
        const lineCents = unitCents * quantity
        remainingCents -= lineCents
        result.push({
          sku: c.item_sku,
          name: c.item_name,
          trend: c.trend,
          gap: c.gap,
          quantity,
          partial: quantity < c.gap,
          unitCost: unitCents / 100,
          lineTotal: lineCents / 100,
          leadTimeDays: c.lead_time_days
        })
      }
      return result
    })

    const allocated = computed(() => {
      const cents = recommendations.value.reduce((sum, r) => sum + Math.round(r.lineTotal * 100), 0)
      return cents / 100
    })
    const remaining = computed(() => Math.round((budget.value - allocated.value) * 100) / 100)
    const orderLeadTime = computed(() => {
      return recommendations.value.reduce((max, r) => Math.max(max, r.leadTimeDays), 0)
    })

    const loadForecasts = async () => {
      try {
        loading.value = true
        error.value = null
        forecasts.value = await api.getDemandForecasts()
        // Default to ~50% of max, snapped to the slider step
        budget.value = Math.round((maxBudget.value * 0.5) / BUDGET_STEP) * BUDGET_STEP
      } catch (err) {
        error.value = t('restocking.loadFailed') + ': ' + err.message
      } finally {
        loading.value = false
      }
    }

    const placeOrder = async () => {
      if (recommendations.value.length === 0 || submitting.value) return
      submitting.value = true
      submitError.value = null
      placedOrder.value = null
      try {
        placedOrder.value = await api.createRestockingOrder({
          budget: budget.value,
          items: recommendations.value.map(r => ({ sku: r.sku, quantity: r.quantity }))
        })
      } catch (err) {
        submitError.value = err.response?.data?.detail || err.message
      } finally {
        submitting.value = false
      }
    }

    onMounted(loadForecasts)

    return {
      t,
      BUDGET_STEP,
      loading,
      error,
      budget,
      maxBudget,
      candidates,
      recommendations,
      allocated,
      remaining,
      orderLeadTime,
      submitting,
      submitError,
      placedOrder,
      money,
      moneyPrecise,
      formatDate,
      placeOrder,
      translateProductName
    }
  }
}
</script>

<style scoped>
.budget-card {
  padding: 1.25rem;
  margin-bottom: 1.5rem;
}

.budget-row {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 0.75rem;
}

.budget-label {
  color: #64748b;
  font-size: 0.875rem;
  font-weight: 600;
}

.budget-value {
  color: #0f172a;
  font-size: 1.25rem;
}

.budget-slider {
  width: 100%;
  accent-color: #0f172a;
}

.budget-scale {
  display: flex;
  justify-content: space-between;
  color: #64748b;
  font-size: 0.75rem;
  margin-top: 0.25rem;
}

.place-order-btn {
  background: #0f172a;
  color: white;
  border: none;
  border-radius: 6px;
  padding: 0.5rem 1rem;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
}

.place-order-btn:hover:not(:disabled) {
  background: #1e293b;
}

.place-order-btn:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.success-banner {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 1rem;
  background: #d1fae5;
  border: 1px solid #a7f3d0;
  color: #065f46;
  padding: 1rem;
  border-radius: 8px;
  margin-bottom: 1rem;
  font-size: 0.938rem;
}

.success-banner a {
  color: #065f46;
  font-weight: 600;
  text-decoration: underline;
}

.num {
  text-align: right;
}

.partial-tag {
  display: inline-block;
  margin-left: 0.5rem;
  padding: 0.125rem 0.5rem;
  border-radius: 6px;
  background: #fed7aa;
  color: #92400e;
  font-size: 0.688rem;
  font-weight: 600;
  text-transform: uppercase;
}

.empty-row {
  text-align: center;
  color: #64748b;
  padding: 2rem;
}
</style>
