"""
DeFi ABM Model - Main simulation orchestrator.

This is the core Mesa model that coordinates:
- Agent creation and management
- Protocol state
- Market conditions
- Data collection for analysis
"""

from typing import Dict, Any, List, Type, Optional
import numpy as np
from mesa import Model
from mesa.time import RandomActivation
from mesa.datacollection import DataCollector

from .agents import (
    BaseEconomicAgent, BorrowerAgent, LenderAgent,
    LiquidatorAgent, MEVBot, GovernanceAttacker
)
from .agents.base_agent import RiskProfile
from .protocols import LendingProtocol, AlgorithmicStablecoin, GovernanceModule
from .markets import MarketState, PriceOracle


class DeFiABM(Model):
    """
    Main Agent-Based Model for DeFi security analysis.

    Coordinates simulation of:
    - Multiple agent types with different strategies
    - Protocol mechanics (lending, stablecoin, governance)
    - Market dynamics
    - MEV and attack scenarios
    """

    def __init__(
        self,
        num_lenders: int = 100,
        num_borrowers: int = 50,
        num_liquidators: int = 10,
        num_mev_bots: int = 5,
        num_governance_attackers: int = 2,
        protocol_type: str = 'lending',  # 'lending', 'stablecoin', or 'both'
        initial_tvl: float = 10000000.0,
        seed: Optional[int] = None,
    ):
        super().__init__()

        if seed is not None:
            np.random.seed(seed)
            self.random.seed(seed)

        # Initialize components
        self.schedule = RandomActivation(self)
        self.market_state = MarketState()
        self.oracle = PriceOracle(initial_price=self.market_state.current_price)

        # Initialize protocol(s)
        self._init_protocols(protocol_type, initial_tvl)

        # Create agents
        self._create_agents(
            num_lenders, num_borrowers, num_liquidators,
            num_mev_bots, num_governance_attackers
        )

        # Data collection
        self.datacollector = DataCollector(
            model_reporters={
                'total_tvl': lambda m: m.protocol.state.total_deposits,
                'utilization': lambda m: m.protocol.utilization_rate,
                'bad_debt': lambda m: m.protocol.state.bad_debt,
                'asset_price': lambda m: m.market_state.current_price,
                'gas_price': lambda m: m.market_state.current_gas_price,
                'num_liquidations': lambda m: len(m.protocol.executed_liquidations),
                'is_solvent': lambda m: m.protocol.is_solvent(),
            },
            agent_reporters={
                'wealth': lambda a: a.portfolio.net_worth,
                'health_factor': lambda a: a.portfolio.health_factor,
                'panic_level': lambda a: a.calculate_panic_level(a.perceive_market()) if hasattr(a, 'calculate_panic_level') else 0,
            }
        )

        # Event log
        self.event_log: List[Dict] = []
        self.agent_action_log: List[Dict] = []

    def _init_protocols(self, protocol_type: str, initial_tvl: float):
        """Initialize the protocol(s) being simulated."""
        if protocol_type == 'lending':
            self.protocol = LendingProtocol(initial_liquidity=initial_tvl)
            self.governance = GovernanceModule(treasury_balance=initial_tvl * 0.1)
        elif protocol_type == 'stablecoin':
            self.protocol = AlgorithmicStablecoin(
                initial_stablecoin_supply=initial_tvl,
                initial_reserve_supply=initial_tvl / 100,
            )
            self.governance = None
        else:  # both
            self.protocol = LendingProtocol(initial_liquidity=initial_tvl)
            self.stablecoin = AlgorithmicStablecoin(
                initial_stablecoin_supply=initial_tvl,
            )
            self.governance = GovernanceModule(treasury_balance=initial_tvl * 0.1)

        self.protocol.governance = self.governance

    def _create_agents(
        self,
        num_lenders: int,
        num_borrowers: int,
        num_liquidators: int,
        num_mev_bots: int,
        num_governance_attackers: int,
    ):
        """Create all agents with varied parameters."""
        agent_id = 0

        # Create lenders with varied risk profiles
        for _ in range(num_lenders):
            risk_profile = np.random.choice(
                [RiskProfile.RISK_AVERSE, RiskProfile.RISK_NEUTRAL, RiskProfile.RISK_SEEKING],
                p=[0.4, 0.4, 0.2]  # Most are risk-averse or neutral
            )
            initial_capital = np.random.lognormal(10, 1)  # Log-normal wealth distribution

            agent = LenderAgent(
                unique_id=agent_id,
                model=self,
                risk_profile=risk_profile,
                initial_capital=initial_capital,
                min_acceptable_apy=np.random.uniform(0.02, 0.10)
            )
            self.schedule.add(agent)

            # Initial deposit
            deposit_amount = initial_capital * np.random.uniform(0.3, 0.8)
            self.protocol.deposit(agent_id, deposit_amount)
            agent.portfolio.cash -= deposit_amount
            agent.portfolio.collateral = deposit_amount

            agent_id += 1

        # Create borrowers
        for _ in range(num_borrowers):
            risk_profile = np.random.choice(
                [RiskProfile.RISK_NEUTRAL, RiskProfile.RISK_SEEKING],
                p=[0.6, 0.4]  # Borrowers tend to be risk-tolerant
            )
            initial_capital = np.random.lognormal(10, 1)
            target_leverage = np.random.uniform(1.5, 4.0)

            agent = BorrowerAgent(
                unique_id=agent_id,
                model=self,
                risk_profile=risk_profile,
                initial_capital=initial_capital,
                target_leverage=target_leverage,
            )
            self.schedule.add(agent)

            # Initial position
            collateral = initial_capital * np.random.uniform(0.5, 0.9)
            self.protocol.deposit(agent_id, collateral)
            agent.portfolio.cash -= collateral
            agent.portfolio.collateral = collateral

            # Initial borrow
            max_borrow = collateral / self.protocol.liquidation_threshold * 0.8
            borrow_amount = max_borrow * np.random.uniform(0.3, 0.7)
            success, actual = self.protocol.borrow(agent_id, borrow_amount)
            if success:
                agent.portfolio.debt = actual
                agent.portfolio.cash += actual

            agent_id += 1

        # Create liquidators
        for _ in range(num_liquidators):
            agent = LiquidatorAgent(
                unique_id=agent_id,
                model=self,
                gas_budget=np.random.uniform(10, 100),
                min_profit_margin=np.random.uniform(0.01, 0.05),
                initial_capital=np.random.uniform(100000, 1000000),
            )
            self.schedule.add(agent)
            agent_id += 1

        # Create MEV bots
        for _ in range(num_mev_bots):
            agent = MEVBot(
                unique_id=agent_id,
                model=self,
                attack_capital=np.random.uniform(500000, 5000000),
            )
            self.schedule.add(agent)
            agent_id += 1

        # Create governance attackers
        for _ in range(num_governance_attackers):
            agent = GovernanceAttacker(
                unique_id=agent_id,
                model=self,
                attack_capital=np.random.uniform(1000000, 10000000),
                flash_loan_access=True,
            )
            self.schedule.add(agent)
            agent_id += 1

    def get_agents_by_type(self, agent_type: str) -> List[BaseEconomicAgent]:
        """Get all agents of a specific type."""
        type_map = {
            'lender': LenderAgent,
            'borrower': BorrowerAgent,
            'liquidator': LiquidatorAgent,
            'mev_bot': MEVBot,
            'governance_attacker': GovernanceAttacker,
        }

        target_type = type_map.get(agent_type)
        if not target_type:
            return []

        return [a for a in self.schedule.agents if isinstance(a, target_type)]

    def get_pending_transactions(self) -> List[Dict]:
        """Get pending transactions for MEV simulation."""
        return self.market_state.mempool

    def get_max_flash_loan(self) -> float:
        """Get maximum available flash loan amount."""
        return self.protocol.available_liquidity * 0.9

    def log_agent_action(
        self,
        agent_id: int,
        action: str,
        market_info: Dict[str, Any],
        reward: float
    ):
        """Log agent action for analysis."""
        self.agent_action_log.append({
            'step': self.schedule.steps,
            'agent_id': agent_id,
            'action': action,
            'price': market_info.get('current_price'),
            'gas_price': market_info.get('gas_price'),
            'reward': reward,
        })

    def step(self):
        """
        Execute one step of the simulation.

        Order:
        1. Update market conditions
        2. Update oracle
        3. Apply protocol interest
        4. All agents act
        5. Collect data
        """
        # 1. Market evolution
        self.market_state.step()

        # 2. Oracle update
        self.oracle.set_true_price(self.market_state.current_price)
        self.oracle.update(
            block=self.market_state.current_block,
            timestamp=self.market_state.current_timestamp
        )

        # 3. Protocol interest accrual
        if hasattr(self.protocol, 'apply_interest'):
            self.protocol.apply_interest(1/365)  # Daily step

        # Update collateral values based on price change
        if hasattr(self.protocol, 'simulate_price_drop'):
            price_change = self.market_state.price_change_24h
            if price_change < 0:
                # Collateral value dropped
                self.protocol.simulate_price_drop(abs(price_change))

        # 4. Agent actions
        self.schedule.step()

        # 5. Data collection
        self.datacollector.collect(self)

        # Clear mempool
        self.market_state.clear_mempool()

    def run_simulation(
        self,
        steps: int = 365,
        shock_schedule: Optional[Dict[int, float]] = None,
    ) -> Dict[str, Any]:
        """
        Run a complete simulation.

        shock_schedule: Dict mapping step number to price drop magnitude
                       e.g., {100: 0.3} means 30% crash at step 100
        """
        shock_schedule = shock_schedule or {}

        for step in range(steps):
            # Apply scheduled shocks
            if step in shock_schedule:
                magnitude = shock_schedule[step]
                self.market_state.simulate_flash_crash(magnitude)
                self.event_log.append({
                    'step': step,
                    'event': 'flash_crash',
                    'magnitude': magnitude,
                })

            self.step()

            # Check for critical events
            if not self.protocol.is_solvent():
                self.event_log.append({
                    'step': step,
                    'event': 'insolvency',
                })

        return self.get_simulation_results()

    def get_simulation_results(self) -> Dict[str, Any]:
        """Compile simulation results for analysis."""
        model_data = self.datacollector.get_model_vars_dataframe()
        agent_data = self.datacollector.get_agent_vars_dataframe()

        return {
            'model_data': model_data,
            'agent_data': agent_data,
            'protocol_stats': self.protocol.get_statistics(),
            'market_stats': self.market_state.get_statistics(),
            'oracle_stats': self.oracle.get_statistics(),
            'events': self.event_log,
            'agent_actions': self.agent_action_log,
            'final_solvency': self.protocol.is_solvent(),
            'total_bad_debt': self.protocol.state.bad_debt,
        }
