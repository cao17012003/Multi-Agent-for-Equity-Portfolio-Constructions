import React, { useState, useEffect } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  TextInput,
  TouchableOpacity,
  Alert,
} from 'react-native';
import { Card, Title, Paragraph, Chip, ActivityIndicator, Button } from 'react-native-paper';
import Icon from 'react-native-vector-icons/MaterialIcons';
import * as Animatable from 'react-native-animatable';

import ApiService from '../services/ApiService';
import { Analysis } from '../types';

export default function AnalysisScreen({ navigation }: any) {
  const [ticker, setTicker] = useState('');
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [loading, setLoading] = useState(false);
  const [analysisHistory, setAnalysisHistory] = useState<Analysis[]>([]);

  const analyzeTicker = async () => {
    if (!ticker.trim()) {
      Alert.alert('Lỗi', 'Vui lòng nhập mã chứng khoán');
      return;
    }

    try {
      setLoading(true);
      const response = await ApiService.analyzeTicker(ticker.trim().toUpperCase());
      
      if (response.success && response.data) {
        setAnalysis(response.data);
        setAnalysisHistory(prev => [response.data!, ...prev.slice(0, 4)]); // Keep last 5
      } else {
        Alert.alert('Lỗi', response.error || 'Không thể phân tích mã chứng khoán này');
      }
    } catch (error) {
      Alert.alert('Lỗi', 'Có lỗi xảy ra khi phân tích');
      console.error('Analysis error:', error);
    } finally {
      setLoading(false);
    }
  };

  const getRecommendationColor = (recommendation: string) => {
    switch (recommendation) {
      case 'BUY': return '#4CAF50';
      case 'SELL': return '#F44336';
      default: return '#FF9800';
    }
  };

  const getRiskColor = (riskLevel: string) => {
    switch (riskLevel) {
      case 'LOW': return '#4CAF50';
      case 'MEDIUM': return '#FF9800';
      case 'HIGH': return '#F44336';
      default: return '#666';
    }
  };

  const getConfidenceColor = (confidence: number) => {
    if (confidence >= 0.8) return '#4CAF50';
    if (confidence >= 0.6) return '#FF9800';
    return '#F44336';
  };

  const renderAnalysisResult = () => {
    if (!analysis) return null;

    return (
      <Animatable.View animation="fadeInUp" delay={200}>
        <Card style={styles.analysisCard}>
          <Card.Content>
            <View style={styles.analysisHeader}>
              <Title style={styles.analysisTitle}>Kết quả phân tích {analysis.ticker}</Title>
              <Chip 
                style={[styles.recommendationChip, { backgroundColor: getRecommendationColor(analysis.recommendation) }]}
                textStyle={styles.chipText}
              >
                {analysis.recommendation}
              </Chip>
            </View>

            <View style={styles.analysisMetrics}>
              <View style={styles.metricItem}>
                <Text style={styles.metricLabel}>Mức độ tự tin</Text>
                <View style={styles.confidenceContainer}>
                  <Text style={[styles.confidenceText, { color: getConfidenceColor(analysis.confidence) }]}>
                    {(analysis.confidence * 100).toFixed(1)}%
                  </Text>
                  <View style={styles.confidenceBar}>
                    <View 
                      style={[
                        styles.confidenceFill, 
                        { 
                          width: `${analysis.confidence * 100}%`,
                          backgroundColor: getConfidenceColor(analysis.confidence)
                        }
                      ]} 
                    />
                  </View>
                </View>
              </View>

              {analysis.priceTarget && (
                <View style={styles.metricItem}>
                  <Text style={styles.metricLabel}>Mục tiêu giá</Text>
                  <Text style={styles.metricValue}>{analysis.priceTarget.toLocaleString('vi-VN')} VND</Text>
                </View>
              )}

              <View style={styles.metricItem}>
                <Text style={styles.metricLabel}>Mức độ rủi ro</Text>
                <Chip 
                  style={[styles.riskChip, { backgroundColor: getRiskColor(analysis.riskLevel) }]}
                  textStyle={styles.chipText}
                >
                  {analysis.riskLevel}
                </Chip>
              </View>
            </View>

            <View style={styles.summaryContainer}>
              <Text style={styles.summaryTitle}>Tóm tắt phân tích</Text>
              <Text style={styles.summaryText}>{analysis.summary}</Text>
            </View>

            <View style={styles.timestampContainer}>
              <Icon name="schedule" size={16} color="#666" />
              <Text style={styles.timestampText}>
                {new Date(analysis.timestamp).toLocaleString('vi-VN')}
              </Text>
            </View>
          </Card.Content>
        </Card>
      </Animatable.View>
    );
  };

  const renderAnalysisHistory = () => {
    if (analysisHistory.length === 0) return null;

    return (
      <Animatable.View animation="fadeInUp" delay={400}>
        <Card style={styles.historyCard}>
          <Card.Content>
            <Title style={styles.historyTitle}>Lịch sử phân tích</Title>
            {analysisHistory.map((item, index) => (
              <TouchableOpacity
                key={`${item.ticker}-${item.timestamp}`}
                style={styles.historyItem}
                onPress={() => setAnalysis(item)}
              >
                <View style={styles.historyLeft}>
                  <Text style={styles.historyTicker}>{item.ticker}</Text>
                  <Text style={styles.historyTime}>
                    {new Date(item.timestamp).toLocaleString('vi-VN')}
                  </Text>
                </View>
                <View style={styles.historyRight}>
                  <Chip 
                    style={[styles.historyChip, { backgroundColor: getRecommendationColor(item.recommendation) }]}
                    textStyle={styles.chipText}
                  >
                    {item.recommendation}
                  </Chip>
                  <Text style={styles.historyConfidence}>
                    {(item.confidence * 100).toFixed(0)}%
                  </Text>
                </View>
              </TouchableOpacity>
            ))}
          </Card.Content>
        </Card>
      </Animatable.View>
    );
  };

  return (
    <ScrollView style={styles.container}>
      {/* Analysis Input */}
      <Animatable.View animation="fadeInDown" delay={100}>
        <Card style={styles.inputCard}>
          <Card.Content>
            <Title style={styles.inputTitle}>Phân tích mã chứng khoán</Title>
            <View style={styles.inputContainer}>
              <TextInput
                style={styles.textInput}
                placeholder="Nhập mã chứng khoán (VD: VNM, HPG)"
                value={ticker}
                onChangeText={setTicker}
                autoCapitalize="characters"
                maxLength={10}
              />
              <Button
                mode="contained"
                onPress={analyzeTicker}
                loading={loading}
                disabled={loading || !ticker.trim()}
                style={styles.analyzeButton}
              >
                Phân tích
              </Button>
            </View>
          </Card.Content>
        </Card>
      </Animatable.View>

      {/* Analysis Result */}
      {renderAnalysisResult()}

      {/* Analysis History */}
      {renderAnalysisHistory()}

      {/* Quick Analysis Buttons */}
      <Animatable.View animation="fadeInUp" delay={600}>
        <Card style={styles.quickCard}>
          <Card.Content>
            <Title style={styles.quickTitle}>Phân tích nhanh</Title>
            <View style={styles.quickButtons}>
              {['FPT', 'CMG', 'ELC', 'DGW', 'PET', 'CTR', 'VGI', 'VMS', 'FOX', 'VTP'].map((symbol) => (
                <TouchableOpacity
                  key={symbol}
                  style={styles.quickButton}
                  onPress={() => {
                    setTicker(symbol);
                    analyzeTicker();
                  }}
                >
                  <Text style={styles.quickButtonText}>{symbol}</Text>
                </TouchableOpacity>
              ))}
            </View>
          </Card.Content>
        </Card>
      </Animatable.View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#F5F5F5',
  },
  inputCard: {
    margin: 16,
    elevation: 4,
  },
  inputTitle: {
    fontSize: 18,
    fontWeight: 'bold',
    marginBottom: 15,
  },
  inputContainer: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  textInput: {
    flex: 1,
    borderWidth: 1,
    borderColor: '#E0E0E0',
    borderRadius: 8,
    paddingHorizontal: 12,
    paddingVertical: 10,
    marginRight: 10,
    fontSize: 16,
    backgroundColor: 'white',
  },
  analyzeButton: {
    backgroundColor: '#2196F3',
  },
  analysisCard: {
    margin: 16,
    marginTop: 0,
    elevation: 4,
  },
  analysisHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 15,
  },
  analysisTitle: {
    fontSize: 18,
    fontWeight: 'bold',
    flex: 1,
  },
  recommendationChip: {
    height: 32,
  },
  chipText: {
    color: 'white',
    fontSize: 12,
    fontWeight: 'bold',
  },
  analysisMetrics: {
    marginBottom: 15,
  },
  metricItem: {
    marginBottom: 10,
  },
  metricLabel: {
    fontSize: 12,
    color: '#666',
    marginBottom: 5,
  },
  metricValue: {
    fontSize: 16,
    fontWeight: '600',
    color: '#333',
  },
  confidenceContainer: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  confidenceText: {
    fontSize: 16,
    fontWeight: 'bold',
    marginRight: 10,
    minWidth: 50,
  },
  confidenceBar: {
    flex: 1,
    height: 8,
    backgroundColor: '#E0E0E0',
    borderRadius: 4,
    overflow: 'hidden',
  },
  confidenceFill: {
    height: '100%',
    borderRadius: 4,
  },
  riskChip: {
    height: 28,
    alignSelf: 'flex-start',
  },
  summaryContainer: {
    marginTop: 15,
    paddingTop: 15,
    borderTopWidth: 1,
    borderTopColor: '#E0E0E0',
  },
  summaryTitle: {
    fontSize: 14,
    fontWeight: 'bold',
    marginBottom: 8,
    color: '#333',
  },
  summaryText: {
    fontSize: 14,
    lineHeight: 20,
    color: '#666',
  },
  timestampContainer: {
    flexDirection: 'row',
    alignItems: 'center',
    marginTop: 10,
  },
  timestampText: {
    fontSize: 12,
    color: '#666',
    marginLeft: 5,
  },
  historyCard: {
    margin: 16,
    marginTop: 0,
    elevation: 4,
  },
  historyTitle: {
    fontSize: 18,
    fontWeight: 'bold',
    marginBottom: 15,
  },
  historyItem: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingVertical: 10,
    borderBottomWidth: 1,
    borderBottomColor: '#E0E0E0',
  },
  historyLeft: {
    flex: 1,
  },
  historyTicker: {
    fontSize: 16,
    fontWeight: 'bold',
    color: '#2196F3',
  },
  historyTime: {
    fontSize: 12,
    color: '#666',
    marginTop: 2,
  },
  historyRight: {
    alignItems: 'flex-end',
  },
  historyChip: {
    height: 24,
    marginBottom: 5,
  },
  historyConfidence: {
    fontSize: 12,
    color: '#666',
  },
  quickCard: {
    margin: 16,
    marginTop: 0,
    elevation: 4,
  },
  quickTitle: {
    fontSize: 18,
    fontWeight: 'bold',
    marginBottom: 15,
  },
  quickButtons: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'space-between',
  },
  quickButton: {
    width: '48%',
    backgroundColor: '#2196F3',
    paddingVertical: 12,
    borderRadius: 8,
    alignItems: 'center',
    marginBottom: 10,
  },
  quickButtonText: {
    color: 'white',
    fontSize: 16,
    fontWeight: 'bold',
  },
});
