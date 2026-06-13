package com.finagent.tools.service;

import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

@Service
public class CardRulesService {

    public Map<String, Object> queryRules(String ruleType) {
        Map<String, Map<String, Object>> rules = Map.of(
                "due_date_change", dueDateChangeRules(),
                "installment", installmentRules()
        );

        if (!rules.containsKey(ruleType)) {
            Map<String, Object> error = new LinkedHashMap<>();
            error.put("error", "未知规则类型: " + ruleType);
            error.put("available", List.copyOf(rules.keySet()));
            return error;
        }
        return rules.get(ruleType);
    }

    private Map<String, Object> dueDateChangeRules() {
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("rule_type", "due_date_change");
        result.put("title", "还款日调整规则");
        result.put("allowed_days", List.of(5, 10, 15, 20, 25));
        result.put("max_changes_per_year", 1);
        result.put("apply_before_due_days", 7);
        result.put("note", "需在当期账单出账后、还款日前 7 天提交申请；每年最多调整 1 次。");
        return result;
    }

    private Map<String, Object> installmentRules() {
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("rule_type", "installment");
        result.put("title", "账单分期规则");
        result.put("min_amount", 500);
        result.put("supported_periods", List.of(3, 6, 9, 12, 18, 24));
        result.put("note", "单笔消费或账单金额需满 500 元方可申请分期。");
        return result;
    }
}
