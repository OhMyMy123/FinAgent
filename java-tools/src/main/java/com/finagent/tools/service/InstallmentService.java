package com.finagent.tools.service;

import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

@Service
public class InstallmentService {

    private static final Set<Integer> SUPPORTED_PERIODS = Set.of(3, 6, 9, 12, 18, 24);

    public Map<String, Object> calculateInstallment(double amount, int periods, double annualFeeRate) {
        if (amount <= 0) {
            Map<String, Object> error = new LinkedHashMap<>();
            error.put("error", "分期金额必须大于 0");
            return error;
        }
        if (!SUPPORTED_PERIODS.contains(periods)) {
            Map<String, Object> error = new LinkedHashMap<>();
            error.put("error", "分期期数仅支持 3/6/9/12/18/24 期");
            error.put("periods", periods);
            return error;
        }

        double monthlyRate = annualFeeRate / 12;
        double totalFee = round2(amount * monthlyRate * periods);
        double totalRepay = round2(amount + totalFee);
        double monthlyPayment = round2(totalRepay / periods);

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("principal", round2(amount));
        result.put("periods", periods);
        result.put("annual_fee_rate", annualFeeRate);
        result.put("total_fee", totalFee);
        result.put("total_repay", totalRepay);
        result.put("monthly_payment", monthlyPayment);
        result.put("fee_desc", String.format("年化手续费约 %.1f%%", annualFeeRate * 100));
        return result;
    }

    private double round2(double value) {
        return Math.round(value * 100.0) / 100.0;
    }
}
