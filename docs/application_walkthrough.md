# Five-minute terminal walkthrough

Start the [portable application](../README.md#try-the-terminal). The following path uses the default Small profile except in the anomaly step.

1. **Executive Overview.** Identify the profile and dataset status. The mature credit snapshot shows about USD 160.88M fictional exposure across 2,713 loans. Check how realized portfolio wealth and behavioral expected loss are scoped independently.
2. **Credit Risk.** In the Behavioral cohort, inspect the December 2016 cutoff. Expected loss is USD 6.78M and realized loss is USD 2.43M. Later immature losses display as unavailable. Switch the migration vintage to see transition probabilities change.
3. **Market Risk.** Choose Equal, Historical and 95% confidence. There are 15 exceptions in 315 Small test observations. Switch to another forecast method and compare the loss series against its threshold.
4. **Portfolio Intelligence.** Compare Equal and Buy Hold. Select a frontier allocation and inspect its weights. Use the portfolio sensitivity calculator with equal weights to estimate 18.16% annualized volatility at the first test origin. This is an estimate from that historical snapshot.
5. **Economic Intelligence and Stress Testing.** Change the forecast horizon and examine uncertainty. The actual Treasury history is separately labeled. In Stress Testing compare the severe adverse and baseline paths. Baseline expected credit loss is USD 8.94M. The investment comparison uses its own USD 1M research notional.
6. **Reprice a bond.** Keep the default 4% yield and raise it by 100 bp. The USD 1,000 bond reprices to about USD 922.05. The same cash-flow routine powers the research calculations.
7. **Anomaly Detection.** Switch to Development and select Ridge. At 1% review capacity, 300 reviews include 83 injected cases and 217 false alerts. Set the hypothetical review cost to USD 7 and verify USD 2,100. Use the next page or a date filter in the separate registered alert explorer.
8. **Model Operations and Data & Research.** Return to Small and locate champion version 1, challenger version 3 and the version 4 block. Look up that applied source’s fingerprint and the separate Treasury publication scope.

[Desktop and responsive screenshots](../reports/milestone_8_validation.md#screenshots)
