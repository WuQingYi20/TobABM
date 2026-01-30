// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "forge-std/Script.sol";
import "forge-std/console.sol";

/**
 * @title FetchAaveData
 * @notice Foundry script to fetch real Aave V3 data for ABM analysis
 *
 * Usage:
 *   forge script script/FetchAaveData.s.sol --rpc-url $ETH_RPC_URL -vvv
 */

interface IPool {
    function getUserAccountData(address user) external view returns (
        uint256 totalCollateralBase,
        uint256 totalDebtBase,
        uint256 availableBorrowsBase,
        uint256 currentLiquidationThreshold,
        uint256 ltv,
        uint256 healthFactor
    );
    function getReservesList() external view returns (address[] memory);
}

interface IPoolDataProvider {
    function getReserveData(address asset) external view returns (
        uint256 unbacked,
        uint256 accruedToTreasuryScaled,
        uint256 totalAToken,
        uint256 totalStableDebt,
        uint256 totalVariableDebt,
        uint256 liquidityRate,
        uint256 variableBorrowRate,
        uint256 stableBorrowRate,
        uint256 averageStableBorrowRate,
        uint256 liquidityIndex,
        uint256 variableBorrowIndex,
        uint40 lastUpdateTimestamp
    );
}

interface IAaveOracle {
    function getAssetPrice(address asset) external view returns (uint256);
}

contract FetchAaveData is Script {
    // Aave V3 Mainnet
    address constant POOL = 0x87870Bca3F3fD6335C3F4ce8392D69350B4fA4E2;
    address constant DATA_PROVIDER = 0x7B4EB56E7CD4b454BA8ff71E4518426369a138a3;
    address constant ORACLE = 0x54586bE62E3c3580375aE3723C145253060Ca0C2;

    // Major assets
    address constant WETH = 0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2;
    address constant USDC = 0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48;
    address constant WBTC = 0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599;

    function run() external view {
        console.log("===========================================");
        console.log("AAVE V3 MAINNET DATA FETCH");
        console.log("===========================================");
        console.log("Block:", block.number);
        console.log("");

        IPool pool = IPool(POOL);
        IPoolDataProvider dataProvider = IPoolDataProvider(DATA_PROVIDER);
        IAaveOracle oracle = IAaveOracle(ORACLE);

        // Get reserves list
        address[] memory reserves = pool.getReservesList();
        console.log("Total reserves:", reserves.length);
        console.log("");

        // Fetch data for major assets
        console.log("--- WETH ---");
        _logAssetData(dataProvider, oracle, WETH, "WETH");

        console.log("--- USDC ---");
        _logAssetData(dataProvider, oracle, USDC, "USDC");

        console.log("--- WBTC ---");
        _logAssetData(dataProvider, oracle, WBTC, "WBTC");

        // Calculate total protocol metrics
        console.log("");
        console.log("===========================================");
        console.log("PROTOCOL TOTALS");
        console.log("===========================================");

        uint256 totalSupply = 0;
        uint256 totalBorrow = 0;

        for (uint i = 0; i < reserves.length && i < 15; i++) {
            try dataProvider.getReserveData(reserves[i]) returns (
                uint256, uint256, uint256 totalAToken,
                uint256 totalStableDebt, uint256 totalVariableDebt,
                uint256, uint256, uint256, uint256, uint256, uint256, uint40
            ) {
                try oracle.getAssetPrice(reserves[i]) returns (uint256 price) {
                    totalSupply += (totalAToken * price) / 1e26;
                    totalBorrow += ((totalStableDebt + totalVariableDebt) * price) / 1e26;
                } catch {}
            } catch {}
        }

        console.log("Total Supply (USD, approx):", totalSupply);
        console.log("Total Borrow (USD, approx):", totalBorrow);

        if (totalSupply > 0) {
            uint256 utilization = (totalBorrow * 10000) / totalSupply;
            console.log("Utilization (bps):", utilization);
        }

        // Sample user health factors
        console.log("");
        console.log("===========================================");
        console.log("SAMPLE USER POSITIONS");
        console.log("===========================================");

        address[3] memory sampleUsers = [
            0x57E04786E231Af3343562C062E0d058F25daCE9E,
            0x8EB8a3b98659Cce290402893d0123abb75E3ab28,
            0x28C6c06298d514Db089934071355E5743bf21d60
        ];

        for (uint i = 0; i < sampleUsers.length; i++) {
            _logUserPosition(pool, sampleUsers[i]);
        }

        console.log("");
        console.log("===========================================");
        console.log("DATA FETCH COMPLETE");
        console.log("===========================================");
    }

    function _logAssetData(
        IPoolDataProvider dataProvider,
        IAaveOracle oracle,
        address asset,
        string memory name
    ) internal view {
        try dataProvider.getReserveData(asset) returns (
            uint256, uint256, uint256 totalAToken,
            uint256 totalStableDebt, uint256 totalVariableDebt,
            uint256 liquidityRate, uint256 variableBorrowRate,
            uint256, uint256, uint256, uint256, uint40
        ) {
            uint256 price = oracle.getAssetPrice(asset);
            uint256 totalBorrow = totalStableDebt + totalVariableDebt;
            uint256 utilization = totalAToken > 0 ? (totalBorrow * 10000) / totalAToken : 0;

            console.log("Asset:", name);
            console.log("  Price (USD, 8 dec):", price);
            console.log("  Total Supply:", totalAToken / 1e18);
            console.log("  Total Borrow:", totalBorrow / 1e18);
            console.log("  Utilization (bps):", utilization);
            console.log("  Supply APY (ray):", liquidityRate);
            console.log("  Borrow APY (ray):", variableBorrowRate);
            console.log("");
        } catch {
            console.log("Failed to fetch data for", name);
        }
    }

    function _logUserPosition(IPool pool, address user) internal view {
        try pool.getUserAccountData(user) returns (
            uint256 totalCollateralBase,
            uint256 totalDebtBase,
            uint256,
            uint256 currentLiquidationThreshold,
            uint256,
            uint256 healthFactor
        ) {
            if (totalDebtBase > 0) {
                console.log("User:", user);
                console.log("  Collateral (8 dec):", totalCollateralBase);
                console.log("  Debt (8 dec):", totalDebtBase);
                console.log("  Health Factor (18 dec):", healthFactor);
                console.log("  Liq Threshold (bps):", currentLiquidationThreshold);
                console.log("  Liquidatable:", healthFactor < 1e18);
                console.log("");
            }
        } catch {
            console.log("Failed to fetch user data");
        }
    }
}
