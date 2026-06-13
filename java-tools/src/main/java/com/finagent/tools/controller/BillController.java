package com.finagent.tools.controller;

import com.finagent.tools.service.BillService;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.LinkedHashMap;
import java.util.Map;

@RestController
@RequestMapping("/api")
public class BillController {

    private final BillService billService;

    public BillController(BillService billService) {
        this.billService = billService;
    }

    @GetMapping(value = "/health", produces = MediaType.APPLICATION_JSON_VALUE)
    public Map<String, Object> health() {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("status", "ok");
        body.put("service", "finagent-java-tools");
        body.put("version", "3.3.0");
        return body;
    }

    @GetMapping(value = "/bills/{month}/summary", produces = MediaType.APPLICATION_JSON_VALUE)
    public Map<String, Object> billSummary(@PathVariable String month) {
        return billService.getBillSummary(month);
    }

    @GetMapping(value = "/bills/{month}/transactions", produces = MediaType.APPLICATION_JSON_VALUE)
    public Map<String, Object> listTransactions(
            @PathVariable String month,
            @RequestParam(name = "minAmount", defaultValue = "0") double minAmount,
            @RequestParam(name = "limit", defaultValue = "20") int limit,
            @RequestParam(name = "merchantKeyword", defaultValue = "") String merchantKeyword
    ) {
        return billService.listTransactions(month, minAmount, limit, merchantKeyword);
    }
}
