"""
Attacker Agents - Models malicious actors in DeFi ecosystems.

This module contains sophisticated attacker models that demonstrate
why ABM is essential for security auditing - these attack patterns
cannot be detected by static analysis or simple fuzzing.
"""

from typing import Dict, Any, List, Optional
from abc import abstractmethod
import numpy as np
from .base_agent import BaseEconomicAgent, RiskProfile


class AttackerAgent(BaseEconomicAgent):
    """
    Base class for malicious actors.

    Attackers have:
    - Larger capital (for meaningful attacks)
    - Lower panic threshold (don't panic sell)
    - Sophisticated strategy execution
    """

    def __init__(
        self,
        unique_id: int,
        model,
        attack_capital: float = 1000000.0,
        **kwargs
    ):
        super().__init__(
            unique_id,
            model,
            risk_profile=RiskProfile.RISK_SEEKING,
            panic_threshold=0.8,  # Attackers don't panic easily
            initial_capital=attack_capital,
            **kwargs
        )
        self.attack_in_progress = False
        self.attack_profit = 0.0
        self.attack_history = []

    @abstractmethod
    def identify_attack_opportunity(self, market_info: Dict[str, Any]) -> Optional[Dict]:
        """Identify if conditions are right for attack."""
        pass

    @abstractmethod
    def execute_attack(self, opportunity: Dict, market_info: Dict[str, Any]) -> float:
        """Execute the attack strategy."""
        pass


class MEVBot(AttackerAgent):
    """
    Models MEV extraction strategies:
    - Sandwich attacks on DEX trades
    - Frontrunning liquidations
    - Backrunning oracle updates

    Critical for detecting:
    - User value extraction vulnerabilities
    - Oracle manipulation windows
    - Transaction ordering dependencies
    """

    def __init__(self, unique_id: int, model, **kwargs):
        super().__init__(unique_id, model, **kwargs)
        self.sandwich_threshold = 1000  # Min trade size to sandwich
        self.frontrun_gas_premium = 2.0  # Multiplier for frontrun gas

    def identify_attack_opportunity(self, market_info: Dict[str, Any]) -> Optional[Dict]:
        """
        Scan mempool for MEV opportunities.

        Returns opportunity dict if found, None otherwise.
        """
        mempool = self.model.get_pending_transactions()

        # Look for large swaps to sandwich
        for tx in mempool:
            if tx['type'] == 'swap' and tx['amount'] > self.sandwich_threshold:
                expected_slippage = self._calculate_slippage(tx)
                profit = self._estimate_sandwich_profit(tx, expected_slippage)

                if profit > 0:
                    return {
                        'type': 'sandwich',
                        'target_tx': tx,
                        'expected_profit': profit,
                        'required_capital': tx['amount'] * 2,
                    }

        # Look for liquidation frontrunning
        for tx in mempool:
            if tx['type'] == 'liquidate':
                profit = self._estimate_frontrun_profit(tx)
                if profit > 0:
                    return {
                        'type': 'frontrun_liquidation',
                        'target_tx': tx,
                        'expected_profit': profit,
                    }

        return None

    def _calculate_slippage(self, swap_tx: Dict) -> float:
        """Calculate expected slippage from a large swap."""
        pool_liquidity = self.model.protocol.get_pool_liquidity(swap_tx['pool'])
        impact = swap_tx['amount'] / pool_liquidity
        return impact * 0.5  # Simplified slippage model

    def _estimate_sandwich_profit(self, tx: Dict, slippage: float) -> float:
        """
        Estimate profit from sandwich attack.

        Sandwich structure:
        1. Frontrun: Buy before victim
        2. Victim's swap executes at worse price
        3. Backrun: Sell at elevated price
        """
        trade_size = tx['amount']
        # Profit is roughly the slippage we induce
        gross_profit = trade_size * slippage * 0.5  # Conservative estimate

        # Gas costs for 2 transactions
        gas_cost = self.model.market_state.current_gas_price * 400000 / 1e9

        return gross_profit - gas_cost

    def _estimate_frontrun_profit(self, liquidation_tx: Dict) -> float:
        """Estimate profit from frontrunning a liquidation."""
        # We would execute the liquidation first, stealing the bonus
        liquidation_bonus = liquidation_tx.get('expected_profit', 0)
        gas_premium_cost = self.model.market_state.current_gas_price * self.frontrun_gas_premium * 300000 / 1e9
        return liquidation_bonus - gas_premium_cost

    def execute_attack(self, opportunity: Dict, market_info: Dict[str, Any]) -> float:
        """Execute MEV attack."""
        if opportunity['type'] == 'sandwich':
            return self._execute_sandwich(opportunity, market_info)
        elif opportunity['type'] == 'frontrun_liquidation':
            return self._execute_frontrun(opportunity, market_info)
        return 0.0

    def _execute_sandwich(self, opportunity: Dict, market_info: Dict[str, Any]) -> float:
        """Execute sandwich attack."""
        protocol = self.model.protocol
        target = opportunity['target_tx']

        # Step 1: Frontrun buy
        frontrun_amount = target['amount'] * 0.8
        if self.portfolio.cash < frontrun_amount:
            return 0.0

        success, tokens_bought = protocol.swap(
            self.unique_id,
            'buy',
            frontrun_amount,
            gas_price=market_info['gas_price'] * 1.5
        )

        if not success:
            return -market_info['gas_price'] * 200000 / 1e9  # Lost gas

        # Step 2: Victim's transaction executes (handled by model)
        # Step 3: Backrun sell
        success, proceeds = protocol.swap(
            self.unique_id,
            'sell',
            tokens_bought,
            gas_price=market_info['gas_price'] * 0.8
        )

        profit = proceeds - frontrun_amount
        gas_cost = market_info['gas_price'] * 400000 / 1e9
        net_profit = profit - gas_cost

        self.attack_profit += net_profit
        self.attack_history.append({
            'type': 'sandwich',
            'profit': net_profit,
            'victim_loss': target['amount'] * 0.02  # Estimated victim loss
        })

        return net_profit

    def _execute_frontrun(self, opportunity: Dict, market_info: Dict[str, Any]) -> float:
        """Execute liquidation frontrun."""
        target = opportunity['target_tx']
        protocol = self.model.protocol

        # Execute liquidation with higher gas
        success, profit, gas_used = protocol.liquidate(
            liquidator_id=self.unique_id,
            borrower_id=target['borrower_id'],
            amount=target['amount'],
            gas_price=market_info['gas_price'] * self.frontrun_gas_premium
        )

        if success:
            net_profit = profit - (gas_used * market_info['gas_price'] * self.frontrun_gas_premium / 1e9)
            self.attack_profit += net_profit
            return net_profit

        return -market_info['gas_price'] * 300000 / 1e9

    def _rational_decision(self, market_info: Dict[str, Any], panic_level: float) -> str:
        """MEV bot is always hunting."""
        opportunity = self.identify_attack_opportunity(market_info)
        if opportunity:
            return 'attack'
        return 'hold'

    def execute_action(self, action: str, market_info: Dict[str, Any]) -> float:
        if action == 'attack':
            opportunity = self.identify_attack_opportunity(market_info)
            if opportunity:
                return self.execute_attack(opportunity, market_info)
        return super().execute_action(action, market_info)


class GovernanceAttacker(AttackerAgent):
    """
    Models governance/voting attacks:
    - Flash loan voting (Beanstalk-style)
    - Vote buying
    - Timelock manipulation

    This is a CRITICAL demonstration of ABM value:
    Static analysis cannot detect these because they require
    modeling the TIMING and COORDINATION of multiple actors.
    """

    def __init__(
        self,
        unique_id: int,
        model,
        flash_loan_access: bool = True,
        **kwargs
    ):
        super().__init__(unique_id, model, **kwargs)
        self.flash_loan_access = flash_loan_access
        self.proposals_submitted = []
        self.votes_cast = []

    def identify_attack_opportunity(self, market_info: Dict[str, Any]) -> Optional[Dict]:
        """
        Identify governance attack opportunities.

        Checks for:
        1. Low voter participation (easier to dominate)
        2. Valuable treasury to drain
        3. Exploitable timelock windows
        """
        governance = self.model.protocol.governance

        # Check current voting power distribution
        total_voting_power = governance.total_voting_power
        current_participation = governance.get_active_participation()

        # Check if flash loan can achieve quorum
        if self.flash_loan_access:
            available_flash_loan = self.model.get_max_flash_loan()
            flash_loan_voting_power = available_flash_loan  # 1:1 token to vote

            quorum = governance.quorum_threshold
            if flash_loan_voting_power > quorum * total_voting_power:
                # Can achieve quorum with flash loan
                treasury_value = governance.treasury_balance

                if treasury_value > 0:
                    return {
                        'type': 'flash_loan_governance',
                        'required_loan': quorum * total_voting_power * 1.1,
                        'treasury_value': treasury_value,
                        'expected_profit': treasury_value * 0.9,  # After costs
                    }

        # Check for low participation windows
        if current_participation < 0.1:  # Less than 10% participating
            # Could dominate with existing holdings
            our_power = self.portfolio.governance_tokens
            if our_power > current_participation * total_voting_power:
                return {
                    'type': 'low_participation_takeover',
                    'our_voting_power': our_power,
                    'expected_profit': governance.treasury_balance * 0.5,
                }

        return None

    def execute_attack(self, opportunity: Dict, market_info: Dict[str, Any]) -> float:
        """Execute governance attack."""
        if opportunity['type'] == 'flash_loan_governance':
            return self._execute_flash_loan_attack(opportunity, market_info)
        elif opportunity['type'] == 'low_participation_takeover':
            return self._execute_participation_attack(opportunity, market_info)
        return 0.0

    def _execute_flash_loan_attack(
        self,
        opportunity: Dict,
        market_info: Dict[str, Any]
    ) -> float:
        """
        Execute Beanstalk-style flash loan governance attack.

        Attack flow (must happen in single transaction):
        1. Flash loan governance tokens
        2. Submit malicious proposal
        3. Vote with borrowed tokens
        4. Execute proposal (if no timelock or bypass)
        5. Repay flash loan from drained treasury
        """
        protocol = self.model.protocol
        governance = protocol.governance

        loan_amount = opportunity['required_loan']

        # Simulate the atomic attack
        # Step 1: Get flash loan
        success, tokens = protocol.flash_loan(loan_amount, 'governance_token')
        if not success:
            return 0.0

        # Step 2: Submit malicious proposal
        proposal_id = governance.submit_proposal(
            proposer=self.unique_id,
            action='drain_treasury',
            target=self.unique_id  # Send funds to attacker
        )

        # Step 3: Vote with flash loaned tokens
        vote_success = governance.vote(
            voter=self.unique_id,
            proposal_id=proposal_id,
            voting_power=tokens,
            vote='yes'
        )

        if not vote_success:
            # Must repay loan, attack failed
            protocol.repay_flash_loan(loan_amount)
            return -market_info['gas_price'] * 500000 / 1e9

        # Step 4: Check if proposal can execute
        # Critical: timelock check
        timelock_delay = governance.timelock_delay

        if timelock_delay == 0 or governance.can_bypass_timelock():
            # Execute immediately
            exec_success, drained_amount = governance.execute_proposal(proposal_id)

            if exec_success:
                # Step 5: Repay flash loan from profits
                protocol.repay_flash_loan(loan_amount)

                profit = drained_amount - (loan_amount * 0.001)  # Flash loan fee
                self.attack_profit += profit
                self.attack_history.append({
                    'type': 'flash_loan_governance',
                    'profit': profit,
                    'treasury_drained': drained_amount,
                })
                return profit

        # Attack failed due to timelock
        protocol.repay_flash_loan(loan_amount)
        return -market_info['gas_price'] * 500000 / 1e9

    def _execute_participation_attack(
        self,
        opportunity: Dict,
        market_info: Dict[str, Any]
    ) -> float:
        """Execute attack during low participation period."""
        governance = self.model.protocol.governance

        # Submit beneficial proposal
        proposal_id = governance.submit_proposal(
            proposer=self.unique_id,
            action='transfer_treasury',
            target=self.unique_id,
            amount=opportunity['expected_profit']
        )

        # Vote with our tokens
        governance.vote(
            voter=self.unique_id,
            proposal_id=proposal_id,
            voting_power=opportunity['our_voting_power'],
            vote='yes'
        )

        self.proposals_submitted.append(proposal_id)

        # This attack requires waiting for timelock
        # Return expected value (discounted for time and risk)
        return opportunity['expected_profit'] * 0.3  # 30% success probability

    def _rational_decision(self, market_info: Dict[str, Any], panic_level: float) -> str:
        """Governance attacker looks for attack windows."""
        opportunity = self.identify_attack_opportunity(market_info)
        if opportunity and opportunity['expected_profit'] > 10000:
            return 'attack'

        # Otherwise accumulate governance tokens
        if self.portfolio.cash > 100000:
            token_price = market_info.get('governance_token_price', 1.0)
            if token_price < 10:  # Cheap accumulation
                return 'buy_governance_tokens'

        return 'hold'

    def execute_action(self, action: str, market_info: Dict[str, Any]) -> float:
        if action == 'attack':
            opportunity = self.identify_attack_opportunity(market_info)
            if opportunity:
                return self.execute_attack(opportunity, market_info)
        elif action == 'buy_governance_tokens':
            amount = self.portfolio.cash * 0.1
            price = market_info.get('governance_token_price', 1.0)
            tokens = amount / price
            self.portfolio.cash -= amount
            self.portfolio.governance_tokens += tokens
            return 0

        return super().execute_action(action, market_info)

    def get_attack_report(self) -> Dict[str, Any]:
        """Generate report of attack attempts and outcomes."""
        return {
            'total_profit': self.attack_profit,
            'attacks_executed': len(self.attack_history),
            'attack_details': self.attack_history,
            'governance_tokens_held': self.portfolio.governance_tokens,
            'proposals_submitted': len(self.proposals_submitted),
        }
