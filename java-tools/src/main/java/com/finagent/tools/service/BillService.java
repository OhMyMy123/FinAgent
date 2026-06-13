package com.finagent.tools.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.annotation.PostConstruct;
import org.springframework.core.io.ClassPathResource;
import org.springframework.stereotype.Service;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@Service
public class BillService {

    private final ObjectMapper objectMapper = new ObjectMapper();
    private JsonNode root;

    @PostConstruct
    void loadData() throws IOException {
        ClassPathResource resource = new ClassPathResource("data/mock_bills.json");
        root = objectMapper.readTree(resource.getInputStream());
    }

    public Map<String, Object> getBillSummary(String month) {
        JsonNode bill = root.path("bills").path(month);
        if (bill.isMissingNode() || bill.isNull()) {
            List<String> available = new ArrayList<>();
            Iterator<String> names = root.path("bills").fieldNames();
            names.forEachRemaining(available::add);
            Map<String, Object> error = new LinkedHashMap<>();
            error.put("error", "未找到 " + month + " 的账单记录");
            error.put("available_months", available);
            return error;
        }

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("user_name", root.path("user_name").asText());
        result.put("card_last4", root.path("card_last4").asText());
        result.put("month", month);
        result.put("total_amount", bill.path("total_amount").asDouble());
        result.put("min_payment", bill.path("min_payment").asDouble());
        result.put("due_date", bill.path("due_date").asText());
        result.put("credit_limit", root.path("credit_limit").asDouble());
        result.put("used_limit", bill.path("used_limit").asDouble());
        return result;
    }

    public Map<String, Object> listTransactions(
            String month,
            double minAmount,
            int limit,
            String merchantKeyword
    ) {
        JsonNode txsNode = root.path("transactions").path(month);
        List<Map<String, Object>> filtered = new ArrayList<>();

        if (txsNode.isArray()) {
            for (JsonNode tx : txsNode) {
                double amount = tx.path("amount").asDouble();
                if (amount < minAmount) {
                    continue;
                }
                String merchant = tx.path("merchant").asText("");
                String category = tx.path("category").asText("");
                if (merchantKeyword != null && !merchantKeyword.isBlank()) {
                    String kw = merchantKeyword.toLowerCase();
                    if (!merchant.toLowerCase().contains(kw) && !category.toLowerCase().contains(kw)) {
                        continue;
                    }
                }
                Map<String, Object> row = new LinkedHashMap<>();
                row.put("date", tx.path("date").asText());
                row.put("merchant", merchant);
                row.put("amount", amount);
                row.put("category", category);
                filtered.add(row);
            }
        }

        filtered.sort(Comparator.comparingDouble((Map<String, Object> m) -> (Double) m.get("amount")).reversed());
        if (limit > 0 && filtered.size() > limit) {
            filtered = filtered.subList(0, limit);
        }

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("month", month);
        result.put("min_amount", minAmount);
        result.put("merchant_keyword", merchantKeyword == null ? "" : merchantKeyword);
        result.put("count", filtered.size());
        result.put("transactions", filtered);
        return result;
    }
}
