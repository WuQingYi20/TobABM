"""
Liquidator Agent - Models MEV bots and liquidation searchers.

Key behaviors modeled:
- Competitive liquidation strategies
- Gas price bidding wars
- Profitability calculations under competition
"""

from typing import Dict, Any, List, Tuple
import numpy as np
from .base_agent import BaseEconomicAgent, RiskProfile


class LiquidatorAgent(BaseEconomicAgent):
    """
    Represents a liquidation bot / MEV searcher.

    Critical for detecting:
    - Liquidation cascade risks
    - Gas auction dynamics that delay liquidations
    - Protocol bad debt accumulation scenarios
    """

    def __init__(
        self,
        unique_id: int,
        model,
        gas_budget: float = 100.0,  # Max ETH willing to spend on gas
        min_profit_margin: float = 0.02,  # 2% minimum profit
        **kwargs
    ):
        # Liquidators are typically risk-neutral profit maximizers
        super().__init__(unique_id, model, RiskProfile.RISK_NEUTRAL, **kwargs)
        self.gas_budget = gas_budget
        self.min_profit_margin = min_profit_margin
        self.successful_liquidations = 0
        self.failed_liquidations = 0
        self.total_profit = 0.0

    def _rational_decision(self, market_info: Dict[str, Any], panic_level: float) -> str:
        """
        Liquidator decision making.

        Always searching for profitable liquidation opportunities.
        """
        opportunities = self._find_liquidation_opportunities()

        if opportunities:
            best_opportunity = self._select_best_opportunity(opportunities, market_info)
            if best_opportunity:
                return 'liquidate'

        return 'hold'

    def _find_liquidation_opportunities(self) -> List[Dict[str, Any]]:
        """
        Scan protocol for liquidatable positions.

        Returns list of opportunities with:
        - borrower_id
        - debt_amount
        - collateral_amount
        - health_factor
        - estimated_profit
        """
        protocol = self.model.protocol
        opportunities = []

        for borrower in self.model.get_agents_by_type('borrower'):
            health = borrower.portfolio.health_factor
            liquidation_threshold = protocol.liquidation_threshold

            if health < liquidation_threshold:
                # Calculate potential profit
                debt = borrower.portfolio.debt
                collateral = borrower.portfolio.collateral
                liquidation_bonus = protocol.liquidation_bonus  # e.g., 0.05 = 5%

                # Maximum liquidatable amount (usually 50% of debt)
                max_liquidation = debt * protocol.max_liquidation_ratio
                profit = max_liquidation * liquidation_bonus

                opportunities.append({
                    'borrower_id': borrower.unique_id,
                    'debt_amount': debt,
                    'collateral_amount': collateral,
                    'health_factor': health,
                    'max_liquidation': max_liquidation,
                    'estimated_profit': profit,
                })

        return opportunities

    def _select_best_opportunity(
        self,
        opportunities: List[Dict[str, Any]],
        market_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Select the most profitable opportunity considering:
        - Gross profit
        - Gas cost (including competition)
        - Execution risk
        """
        if not opportunities:
            return None

        gas_price = market_info.get('gas_price', 50)
        num_competing_liquidators = market_info.get('active_liquidators', 1)

        best = None
        best_net_profit = 0

        for opp in opportunities:
            gross_profit = opp['estimated_profit']

            # Gas cost estimation with competition premium
            base_gas = 300000  # Gas units for liquidation
            competition_multiplier = 1 + (num_competing_liquidators - 1) * 0.5
            gas_cost = base_gas * gas_price * competition_multiplier / 1e9

            # Execution risk: lower health = more urgent = higher competition
            execution_probability = max(0.1, 1 - num_competing_liquidators * 0.15)
            if opp['health_factor'] < 0.8:
                execution_probability *= 0.8  # Very competitive

            expected_net = (gross_profit - gas_cost) * execution_probability

            if expected_net > best_net_profit and expected_net > gross_profit * self.min_profit_margin:
                best_net_profit = expected_net
                best = opp

        return best

    def calculate_optimal_gas_price(
        self,
        opportunity: Dict[str, Any],
        market_info: Dict[str, Any]
    ) -> float:
        """
        Calculate optimal gas price for competitive liquidation.

        This models the MEV gas auction dynamics that can
        cause liquidation delays during market crashes.
        """
        base_gas_price = market_info.get('gas_price', 50)
        profit = opportunity['estimated_profit']
        gas_units = 300000

        # Maximum gas price that maintains profitability
        max_gas_price = (profit * (1 - self.min_profit_margin)) / gas_units * 1e9

        # Competitive bidding strategy
        num_competitors = market_info.get('active_liquidators', 1)
        urgency = 1.0 - opportunity['health_factor']  # Lower health = more urgent

        # Bid higher with more competition and urgency
        bid_multiplier = 1 + (num_competitors * 0.3) + (urgency * 0.5)
        optimal_gas = min(base_gas_price * bid_multiplier, max_gas_price)

        return max(base_gas_price, optimal_gas)

    def execute_action(self, action: str, market_info: Dict[str, Any]) -> float:
        """Execute liquidator actions."""
        if action != 'liquidate':
            return super().execute_action(action, market_info)

        opportunities = self._find_liquidation_opportunities()
        best = self._select_best_opportunity(opportunities, market_info)

        if not best:
            return 0.0

        protocol = self.model.protocol
        gas_price = self.calculate_optimal_gas_price(best, market_info)

        # Attempt liquidation
        success, actual_profit, gas_used = protocol.liquidate(
            liquidator_id=self.unique_id,
            borrower_id=best['borrower_id'],
            amount=best['max_liquidation'],
            gas_price=gas_price
        )

        if success:
            self.successful_liquidations += 1
            net_profit = actual_profit - (gas_used * gas_price / 1e9)
            self.total_profit += net_profit
            self.portfolio.cash += net_profit
            return net_profit
        else:
            self.failed_liquidations += 1
            gas_cost = gas_used * gas_price / 1e9
            self.portfolio.cash -= gas_cost
            return -gas_cost

    def get_statistics(self) -> Dict[str, Any]:
        """Return liquidator performance statistics."""
        total_attempts = self.successful_liquidations + self.failed_liquidations
        success_rate = self.successful_liquidations / max(1, total_attempts)

        return {
            'successful_liquidations': self.successful_liquidations,
            'failed_liquidations': self.failed_liquidations,
            'success_rate': success_rate,
            'total_profit': self.total_profit,
            'avg_profit_per_success': self.total_profit / max(1, self.successful_liquidations),
        }
