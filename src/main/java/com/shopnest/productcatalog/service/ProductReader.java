package com.shopnest.productcatalog.service;

import com.shopnest.productcatalog.dto.ProductDto;
import com.shopnest.productcatalog.mappers.ProductMapper;
import org.springframework.cache.annotation.Cacheable;
import org.springframework.stereotype.Service;

import java.util.UUID;

@Service
public class ProductReader {

    private final IProductService productService;
    private final ProductMapper productMapper;

    public ProductReader(IProductService productService, ProductMapper productMapper) {
        this.productService = productService;
        this.productMapper = productMapper;
    }

    @Cacheable(cacheNames = "product", key = "#id", unless = "#result == null")
    public ProductDto read(UUID id) {
        return productMapper.toDto(productService.getProductById(id));
    }
}