package com.finagent.tools.controller;

import com.finagent.tools.service.CardRulesService;
import com.finagent.tools.service.InstallmentService;
import com.finagent.tools.service.TicketService;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api")
public class CardToolsController {

    private final CardRulesService cardRulesService;
    private final InstallmentService installmentService;
    private final TicketService ticketService;

    public CardToolsController(
            CardRulesService cardRulesService,
            InstallmentService installmentService,
            TicketService ticketService
    ) {
        this.cardRulesService = cardRulesService;
        this.installmentService = installmentService;
        this.ticketService = ticketService;
    }

    @GetMapping(value = "/card-rules/{ruleType}", produces = MediaType.APPLICATION_JSON_VALUE)
    public Map<String, Object> cardRules(@PathVariable String ruleType) {
        return cardRulesService.queryRules(ruleType);
    }

    @GetMapping(value = "/installments/calculate", produces = MediaType.APPLICATION_JSON_VALUE)
    public Map<String, Object> calculateInstallment(
            @RequestParam double amount,
            @RequestParam int periods,
            @RequestParam(name = "annualFeeRate", defaultValue = "0.072") double annualFeeRate
    ) {
        return installmentService.calculateInstallment(amount, periods, annualFeeRate);
    }

    @PostMapping(value = "/tickets", consumes = MediaType.APPLICATION_JSON_VALUE, produces = MediaType.APPLICATION_JSON_VALUE)
    public Map<String, Object> createTicket(@RequestBody Map<String, Object> body) {
        String ticketType = String.valueOf(body.getOrDefault("ticket_type", "general"));
        String title = String.valueOf(body.getOrDefault("title", ""));
        @SuppressWarnings("unchecked")
        Map<String, Object> payload = (Map<String, Object>) body.getOrDefault("payload", Map.of());
        return ticketService.createTicket(ticketType, title, payload);
    }
}
