"""
Base Economic Agent for DeFi ABM Simulations

This module provides the foundational agent class that all specialized
agents (borrowers, lenders, liquidators, attackers) inherit from.
"""

from enum import Enum
from typing import Optional, Dict, Any
from dataclasses import dataclass, field
import numpy as np
from mesa import Agent


class RiskProfile(Enum):
    """Agent risk tolerance profiles based on behavioral economics."""
    RISK_AVERSE = "risk_averse"      # Conservative, early withdrawers
    RISK_NEUTRAL = "risk_neutral"    # Rational expected value maximizers
    RISK_SEEKING = "risk_seeking"    # Aggressive, leverage maximizers


@dataclass
class Portfolio:
    """Agent's financial position in the protocol."""
    collateral: float = 0.0          # Deposited collateral value
    debt: float = 0.0                # Outstanding debt
    liquidity_tokens: float = 0.0   # LP tokens held
    governance_tokens: float = 0.0  # Voting power
    cash: float = 10000.0           # Available capital

    @property
    def health_factor(self) -> float:
        """Calculate position health (collateral / debt ratio)."""
        if self.debt <= 0:
            return float('inf')
        return self.collateral / self.debt

    @property
    def net_worth(self) -> float:
        """Total portfolio value."""
        return self.collateral - self.debt + self.cash + self.liquidity_tokens


@dataclass
class AgentMemory:
    """
    Agent's memory of past market states and outcomes.
    Used for adaptive strategy learning.
    """
    price_history: list = field(default_factory=list)
    action_history: list = field(default_factory=list)
    reward_history: list = field(default_factory=list)
    panic_events_witnessed: int = 0

    def update(self, price: float, action: str, reward: float):
        self.price_history.append(price)
        self.action_history.append(action)
        self.reward_history.append(reward)
        # Keep memory bounded
        if len(self.price_history) > 100:
            self.price_history.pop(0)
            self.action_history.pop(0)
            self.reward_history.pop(0)


class BaseEconomicAgent(Agent):
    """
    Base class for all economic agents in DeFi simulations.

    Key Features:
    - Risk profiling based on behavioral economics
    - Panic threshold modeling (critical for bank run detection)
    - Adaptive strategy based on market memory
    - Gas cost awareness for realistic MEV modeling

    This design allows us to simulate emergent behaviors that
    static analysis tools cannot detect.
    """

    def __init__(
        self,
        unique_id: int,
        model,
        risk_profile: RiskProfile = RiskProfile.RISK_NEUTRAL,
        panic_threshold: float = 0.3,
        initial_capital: float = 10000.0
    ):
        super().__init__(unique_id, model)

        self.risk_profile = risk_profile
        self.panic_threshold = panic_threshold  # Price drop % that triggers panic
        self.portfolio = Portfolio(cash=initial_capital)
        self.memory = AgentMemory()

        # Behavioral parameters calibrated from empirical DeFi data
        self._setup_behavioral_params()

    def _setup_behavioral_params(self):
        """
        Set behavioral parameters based on risk profile.
        These values are calibrated from historical DeFi user behavior.
        """
        if self.risk_profile == RiskProfile.RISK_AVERSE:
            self.max_leverage = 1.5
            self.withdrawal_sensitivity = 0.8  # Quick to withdraw
            self.herd_following = 0.7          # Follows crowd behavior
            self.information_delay = 1         # Reacts quickly

        elif self.risk_profile == RiskProfile.RISK_NEUTRAL:
            self.max_leverage = 2.5
            self.withdrawal_sensitivity = 0.5
            self.herd_following = 0.4
            self.information_delay = 2

        else:  # RISK_SEEKING
            self.max_leverage = 5.0
            self.withdrawal_sensitivity = 0.2  # Holds through volatility
            self.herd_following = 0.2
            self.information_delay = 3         # Slower to react

    def perceive_market(self) -> Dict[str, Any]:
        """
        Gather market information available to this agent.
        Models information asymmetry and delays.
        """
        market = self.model.market_state

        # Apply information delay based on agent type
        delayed_price = market.get_price(delay=self.information_delay)

        return {
            'current_price': delayed_price,
            'price_change_24h': market.price_change_24h,
            'total_tvl': market.total_value_locked,
            'utilization_rate': market.utilization_rate,
            'gas_price': market.current_gas_price,
            'withdrawal_queue_size': market.pending_withdrawals,
        }

    def calculate_panic_level(self, market_info: Dict[str, Any]) -> float:
        """
        Calculate agent's current panic level (0.0 - 1.0).

        This is the KEY innovation for bank run detection:
        - Traditional fuzzing: random inputs
        - ABM approach: models psychological contagion

        Returns a value between 0 (calm) and 1 (maximum panic).
        """
        panic = 0.0

        # Factor 1: Price drop impact
        price_drop = -min(0, market_info['price_change_24h'])
        if price_drop > self.panic_threshold:
            panic += 0.4 * (price_drop / self.panic_threshold)

        # Factor 2: Herd behavior (seeing others withdraw)
        withdrawal_pressure = market_info['withdrawal_queue_size'] / max(1, market_info['total_tvl'])
        panic += self.herd_following * withdrawal_pressure * 0.3

        # Factor 3: Personal position health
        if self.portfolio.health_factor < 1.5:
            panic += 0.3 * (1.5 - self.portfolio.health_factor)

        # Factor 4: Memory of past panic events (trauma modeling)
        if self.memory.panic_events_witnessed > 0:
            panic += 0.1 * min(self.memory.panic_events_witnessed, 3)

        return min(1.0, panic * self.withdrawal_sensitivity)

    def decide_action(self, market_info: Dict[str, Any]) -> str:
        """
        Core decision-making function.
        Override in subclasses for specialized behavior.

        Returns action string: 'hold', 'deposit', 'withdraw', 'borrow', 'repay', 'liquidate'
        """
        panic_level = self.calculate_panic_level(market_info)

        # High panic triggers withdrawal regardless of other factors
        if panic_level > 0.7:
            self.memory.panic_events_witnessed += 1
            return 'withdraw'

        # Default rational behavior
        return self._rational_decision(market_info, panic_level)

    def _rational_decision(self, market_info: Dict[str, Any], panic_level: float) -> str:
        """
        Rational decision making under normal conditions.
        Subclasses override this for specialized strategies.
        """
        return 'hold'

    def execute_action(self, action: str, market_info: Dict[str, Any]) -> float:
        """
        Execute the decided action and return the reward/loss.

        This interfaces with the protocol (either simulated or real smart contract).
        """
        protocol = self.model.protocol
        reward = 0.0

        if action == 'withdraw':
            amount = self.portfolio.collateral * 0.5  # Withdraw half
            success, actual_amount = protocol.withdraw(self.unique_id, amount)
            if success:
                self.portfolio.collateral -= actual_amount
                self.portfolio.cash += actual_amount
                reward = actual_amount * 0.01  # Small positive reward for safety
            else:
                reward = -100  # Penalty for failed withdrawal (liquidity crisis)

        elif action == 'deposit':
            amount = self.portfolio.cash * 0.3
            success = protocol.deposit(self.unique_id, amount)
            if success:
                self.portfolio.cash -= amount
                self.portfolio.collateral += amount
                reward = market_info.get('deposit_apy', 0.05) * amount

        # ... other actions implemented similarly

        self.memory.update(market_info['current_price'], action, reward)
        return reward

    def step(self):
        """
        Called each simulation tick.
        This is the main ABM loop entry point.
        """
        market_info = self.perceive_market()
        action = self.decide_action(market_info)
        reward = self.execute_action(action, market_info)

        # Log for analysis
        self.model.log_agent_action(self.unique_id, action, market_info, reward)
